package main

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"runtime/pprof"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/quic-go/quic-go"
	"github.com/quic-go/quic-go/http3"
	ratelimit "golang.org/x/time/rate"
)

type ticketKey struct{}
type ticket struct{ once sync.Once }

type measurements struct {
	offered        atomic.Int64
	admitted       atomic.Int64
	rejectedRate   atomic.Int64
	rejectedCap    atomic.Int64
	completed      atomic.Int64
	failed         atomic.Int64
	pending        atomic.Int64
	peak           atomic.Int64
	verifyCalls    atomic.Int64
	retryDecisions atomic.Int64
}

type admission struct {
	mu     sync.Mutex
	rate   float64
	burst  float64
	tokens float64
	last   time.Time
	cap    int64
	m      *measurements
}

func (a *admission) take() (bool, string) {
	a.mu.Lock()
	defer a.mu.Unlock()
	now := time.Now()
	if a.rate > 0 {
		a.tokens = min(a.burst, a.tokens+now.Sub(a.last).Seconds()*a.rate)
		a.last = now
	}
	if a.cap > 0 && a.m.pending.Load() >= a.cap {
		return false, "cap"
	}
	if a.rate > 0 && a.tokens < 1 {
		return false, "rate"
	}
	if a.rate > 0 {
		a.tokens--
	}
	n := a.m.pending.Add(1)
	if n > a.m.peak.Load() {
		a.m.peak.Store(n)
	}
	return true, ""
}

func (m *measurements) release(t *ticket, success bool) {
	t.once.Do(func() {
		m.pending.Add(-1)
		if success {
			m.completed.Add(1)
		} else {
			m.failed.Add(1)
		}
	})
}

type observedListener struct {
	*quic.EarlyListener
	m *measurements
}

func (l *observedListener) Accept(ctx context.Context) (*quic.Conn, error) {
	conn, err := l.EarlyListener.Accept(ctx)
	if err != nil {
		return nil, err
	}
	t, ok := conn.Context().Value(ticketKey{}).(*ticket)
	if !ok {
		return nil, errors.New("missing admission ticket")
	}
	go func() {
		select {
		case <-conn.HandshakeComplete():
			l.m.release(t, true)
		case <-conn.Context().Done():
			select {
			case <-conn.HandshakeComplete():
				l.m.release(t, true)
			default:
				l.m.release(t, false)
			}
		}
	}()
	return conn, nil
}

// adaptiveController v2 uses instantaneous Retry pass-through ratio (admit_rate / verify_rate)
// and handshake completion rate (complete_rate) to separate A1, A2, and legitimate Flash Crowd
// without delayed-feedback confounding from 2s idle-timeout expirations.
type adaptiveController struct {
	mu           sync.RWMutex
	enabled      bool
	mode         string
	retryActive  bool
	lowThresh    float64
	highThresh   float64
	lastVerify   int64
	lastComplete int64
	lastFail     int64
	lastAdmit    int64
	modeSwitches int64
	modeTicks    int
	series       []map[string]any
	startTime    time.Time
}

func newAdaptiveController(enabled bool, lowThresh, highThresh float64) *adaptiveController {
	return &adaptiveController{
		enabled:    enabled,
		mode:       "normal",
		lowThresh:  lowThresh,
		highThresh: highThresh,
		startTime:  time.Now(),
	}
}

func (ac *adaptiveController) shouldRetry() bool {
	ac.mu.RLock()
	defer ac.mu.RUnlock()
	return ac.retryActive
}

func (ac *adaptiveController) step(m *measurements, dt float64) {
	if dt <= 0 {
		dt = 0.5
	}
	v := m.verifyCalls.Load()
	c := m.completed.Load()
	f := m.failed.Load()
	ad := m.admitted.Load()
	pend := m.pending.Load()
	ret := m.retryDecisions.Load()

	dv := float64(v-ac.lastVerify) / dt
	dc := float64(c-ac.lastComplete) / dt
	df := float64(f-ac.lastFail) / dt
	dad := float64(ad-ac.lastAdmit) / dt
	ac.lastVerify, ac.lastComplete, ac.lastFail, ac.lastAdmit = v, c, f, ad

	passThrough := 0.0
	if dv >= 1.0 {
		passThrough = dad / dv
	}
	compOfAdmit := 1.0
	if dad >= 1.0 {
		compOfAdmit = dc / dad
	}

	ac.mu.Lock()
	defer ac.mu.Unlock()

	if ac.enabled {
		prevMode := ac.mode
		ac.modeTicks++

		switch ac.mode {
		case "normal":
			if dv >= ac.highThresh {
				if dc >= 30.0 && compOfAdmit >= 0.55 {
					ac.mode = "flash_ok"
					ac.retryActive = false
				} else {
					ac.mode = "retry_a1"
					ac.retryActive = true
				}
			}

		case "retry_a1":
			// Wait at least 1 tick (0.5s) after entering retry_a1 before evaluating pass-through
			if dv < ac.lowThresh && pend < 20 {
				ac.mode = "normal"
				ac.retryActive = false
			} else if ac.modeTicks >= 2 {
				if dc >= 30.0 && compOfAdmit >= 0.55 {
					// Legitimate flash crowd passing Retry and completing!
					ac.mode = "flash_ok"
					ac.retryActive = false
				} else if passThrough >= 0.55 && dc < 25.0 {
					// High token pass-through with low completion -> A2 flood!
					// Retry is not filtering attackers; turn Retry OFF to avoid extra work.
					ac.mode = "bypass_a2"
					ac.retryActive = false
				}
				// Otherwise passThrough < 0.55 -> Retry IS filtering A1 effectively; stay in retry_a1!
			}

		case "bypass_a2":
			if dv < ac.lowThresh && pend < 20 {
				ac.mode = "normal"
				ac.retryActive = false
			} else if dc >= 30.0 && compOfAdmit >= 0.55 {
				ac.mode = "flash_ok"
				ac.retryActive = false
			} else if ac.modeTicks >= 12 {
				// Every 6s, briefly re-probe with retry_a1 in case workload shifted back to A1
				ac.mode = "retry_a1"
				ac.retryActive = true
			}

		case "flash_ok":
			if dv < ac.lowThresh && pend < 20 {
				ac.mode = "normal"
				ac.retryActive = false
			} else if dv >= ac.highThresh && dc < 25.0 && pend >= 35 {
				// Completion dropped while arrival stayed high -> shifted to attack
				ac.mode = "retry_a1"
				ac.retryActive = true
			}
		}

		if ac.mode != prevMode {
			ac.modeSwitches++
			ac.modeTicks = 0
		}
	}

	ac.series = append(ac.series, map[string]any{
		"t_s":           round3(time.Since(ac.startTime).Seconds()),
		"mode":          ac.mode,
		"retry_active":  ac.retryActive,
		"verify_rate":   round2(dv),
		"admit_rate":    round2(dad),
		"complete_rate": round2(dc),
		"fail_rate":     round2(df),
		"pass_through":  round3(passThrough),
		"pending":       pend,
		"retry_total":   ret,
	})
}

func round2(x float64) float64 { return float64(int64(x*100+0.5)) / 100 }
func round3(x float64) float64 { return float64(int64(x*1000+0.5)) / 1000 }

func main() {
	addr := flag.String("addr", "0.0.0.0:8443", "listen address host:port")
	certPath := flag.String("cert", "lab.crt", "TLS certificate path")
	keyPath := flag.String("key", "lab.key", "TLS private key path")
	retry := flag.Bool("retry", false, "require Always Retry")
	verifyRate := flag.Float64("verify-rate", 0, "unvalidated attempts/s allowed without Retry; zero disables load-triggered Retry")
	verifyBurst := flag.Int("verify-burst", 32, "token bucket burst for verify-rate")
	adaptive := flag.Bool("adaptive", false, "enable progress-aware adaptive Retry controller v2")
	adaptLow := flag.Float64("adapt-low", 25, "adaptive low verify rate threshold (attempts/s)")
	adaptHigh := flag.Float64("adapt-high", 45, "adaptive high verify rate threshold (attempts/s)")
	timeout := flag.Duration("idle-handshake", 2*time.Second, "native handshake idle timeout; total is twice this")
	rate := flag.Float64("admit-rate", 0, "global admission/s; zero disables")
	burst := flag.Float64("admit-burst", 32, "admission token bucket burst")
	capLimit := flag.Int64("admit-cap", 0, "incomplete handshake cap; zero disables")
	metricsPath := flag.String("metrics", "", "JSON summary at process stop")
	cpuProfPath := flag.String("cpuprofile", "", "optional Go CPU pprof output path")
	flag.Parse()

	observe := os.Getenv("QUIC_LAB_OBSERVE") != "0"
	if !observe && (*rate > 0 || *capLimit > 0 || *adaptive) {
		log.Fatal("observer-off control cannot enable admission limits or adaptive controller")
	}

	var profFile *os.File
	if *cpuProfPath != "" {
		f, err := os.Create(*cpuProfPath)
		if err != nil {
			log.Fatal(err)
		}
		profFile = f
		if err := pprof.StartCPUProfile(profFile); err != nil {
			log.Fatal(err)
		}
	}

	m := &measurements{}
	a := &admission{rate: *rate, burst: *burst, tokens: *burst, last: time.Now(), cap: *capLimit, m: m}
	ac := newAdaptiveController(*adaptive, *adaptLow, *adaptHigh)

	ticker := time.NewTicker(500 * time.Millisecond)
	go func() {
		last := time.Now()
		for t := range ticker.C {
			ac.step(m, t.Sub(last).Seconds())
			last = t
		}
	}()

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGTERM, os.Interrupt)
	go func() {
		<-stop
		ticker.Stop()
		if profFile != nil {
			pprof.StopCPUProfile()
			_ = profFile.Close()
		}
		ac.mu.RLock()
		seriesCopy := append([]map[string]any(nil), ac.series...)
		switches := ac.modeSwitches
		finalMode := ac.mode
		ac.mu.RUnlock()

		summary := map[string]any{
			"server_version":                    "server_phys_v2",
			"addr":                              *addr,
			"admission_observer":                observe,
			"adaptive":                          *adaptive,
			"adaptive_low":                      *adaptLow,
			"adaptive_high":                     *adaptHigh,
			"adaptive_switches":                 switches,
			"adaptive_final_mode":               finalMode,
			"unvalidated_callbacks":             m.verifyCalls.Load(),
			"retry_decisions":                   m.retryDecisions.Load(),
			"verify_rate":                       *verifyRate,
			"verify_burst":                      *verifyBurst,
			"offered":                           m.offered.Load(),
			"admitted":                          m.admitted.Load(),
			"rejected_rate":                     m.rejectedRate.Load(),
			"rejected_cap":                      m.rejectedCap.Load(),
			"observed_handshake_completed":      m.completed.Load(),
			"closed_before_observed_completion": m.failed.Load(),
			"pending_at_stop":                   m.pending.Load(),
			"pending_peak":                      m.peak.Load(),
			"retry":                             *retry,
			"idle_handshake_ns":                 int64(*timeout),
			"admit_rate":                        *rate,
			"admit_burst":                       *burst,
			"admit_cap":                         *capLimit,
			"telemetry":                         seriesCopy,
		}
		b, e := json.MarshalIndent(summary, "", "  ")
		if e != nil {
			log.Fatal(e)
		}
		if *metricsPath != "" {
			if e = os.WriteFile(*metricsPath, b, 0600); e != nil {
				log.Fatal(e)
			}
		}
		os.Exit(0)
	}()

	pair, err := tls.LoadX509KeyPair(*certPath, *keyPath)
	if err != nil {
		log.Fatal(err)
	}
	tlsConf := &tls.Config{MinVersion: tls.VersionTLS13, Certificates: []tls.Certificate{pair}}
	handler := http.NewServeMux()
	handler.HandleFunc("/payload.txt", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/plain")
		fmt.Fprint(w, "quic-lab-ok\n")
	})

	udp, err := net.ListenPacket("udp4", *addr)
	if err != nil {
		log.Fatal(err)
	}
	tcp, err := net.Listen("tcp4", *addr)
	if err != nil {
		log.Fatal(err)
	}

	verifyLimiter := ratelimit.NewLimiter(ratelimit.Limit(*verifyRate), *verifyBurst)
	tr := &quic.Transport{
		Conn: udp,
		VerifySourceAddress: func(net.Addr) bool {
			m.verifyCalls.Add(1)
			var decision bool
			if *adaptive {
				decision = ac.shouldRetry()
			} else {
				decision = *retry || (*verifyRate > 0 && !verifyLimiter.Allow())
			}
			if decision {
				m.retryDecisions.Add(1)
			}
			return decision
		},
	}

	if observe {
		tr.ConnContext = func(ctx context.Context, _ *quic.ClientInfo) (context.Context, error) {
			m.offered.Add(1)
			ok, reason := a.take()
			if !ok {
				if reason == "cap" {
					m.rejectedCap.Add(1)
				} else {
					m.rejectedRate.Add(1)
				}
				return nil, errors.New("lab admission budget exceeded")
			}
			m.admitted.Add(1)
			t := &ticket{}
			go func() {
				<-ctx.Done()
				m.release(t, false)
			}()
			return context.WithValue(ctx, ticketKey{}, t), nil
		}
	}

	listener, err := tr.ListenEarly(http3.ConfigureTLSConfig(tlsConf.Clone()), &quic.Config{HandshakeIdleTimeout: *timeout})
	if err != nil {
		log.Fatal(err)
	}
	h2 := &http.Server{Handler: handler, TLSConfig: tlsConf.Clone(), ReadHeaderTimeout: 60 * time.Second}
	go func() { log.Fatal(h2.ServeTLS(tcp, *certPath, *keyPath)) }()
	h3 := &http3.Server{Handler: handler}
	if observe {
		log.Fatal(h3.ServeListener(&observedListener{listener, m}))
	}
	log.Fatal(h3.ServeListener(listener))
}

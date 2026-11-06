package main

import (
	"context"
	"crypto/rand"
	"crypto/rsa"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/csv"
	"encoding/pem"
	"flag"
	"fmt"
	quic "github.com/quic-go/quic-go"
	"golang.org/x/time/rate"
	"io"
	"log"
	"math/big"
	"net"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

type key struct{}
type attempt struct{ once sync.Once }

func certificate() tls.Certificate {
	k, e := rsa.GenerateKey(rand.Reader, 2048)
	if e != nil {
		panic(e)
	}
	t := &x509.Certificate{SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: "quic-lab"}, NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(24 * time.Hour), KeyUsage: x509.KeyUsageDigitalSignature | x509.KeyUsageKeyEncipherment, ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth}}
	d, e := x509.CreateCertificate(rand.Reader, t, t, &k.PublicKey, k)
	if e != nil {
		panic(e)
	}
	c, e := tls.X509KeyPair(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: d}), pem.EncodeToMemory(&pem.Block{Type: "RSA PRIVATE KEY", Bytes: x509.MarshalPKCS1PrivateKey(k)}))
	if e != nil {
		panic(e)
	}
	return c
}
func rss() int64 {
	b, _ := os.ReadFile("/proc/self/status")
	for _, l := range strings.Split(string(b), "\n") {
		if strings.HasPrefix(l, "VmRSS:") {
			f := strings.Fields(l)
			n, _ := strconv.ParseInt(f[1], 10, 64)
			return n * 1024
		}
	}
	return -1
}
func main() {
	addr := flag.String("listen", "0.0.0.0:4433", "UDP bind address")
	policy := flag.String("policy", "never", "never|always|static|adaptive")
	threshold := flag.Float64("rate", 100, "static rate/s; adaptive high rate EWMA")
	pendingHigh := flag.Int64("pending-high", 100, "adaptive pending high watermark")
	timeout := flag.Duration("handshake-timeout", 5*time.Second, "maximum handshake idle timeout")
	metrics := flag.String("metrics", "server.csv", "CSV output")
	flag.Parse()
	if *threshold <= 0 || *pendingHigh <= 0 {
		log.Fatal("thresholds must be positive")
	}
	if *policy != "never" && *policy != "always" && *policy != "static" && *policy != "adaptive" {
		log.Fatal("invalid policy")
	}
	f, e := os.Create(*metrics)
	if e != nil {
		log.Fatal(e)
	}
	defer f.Close()
	w := csv.NewWriter(f)
	defer w.Flush()
	w.Write([]string{"unix_time", "unvalidated_callbacks_total", "retry_decisions_total", "admitted_total", "pending", "completed_total", "failed_before_completion_total", "rss_bytes", "rate_ewma", "retry_mode", "mode_switches"})
	w.Flush()
	var callbacks, retries, admitted, pending, completed, failed, switches atomic.Int64
	var mode atomic.Bool
	limiter := rate.NewLimiter(rate.Limit(*threshold), max(1, int(*threshold)))
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	conn, e := net.ListenPacket("udp", *addr)
	if e != nil {
		log.Fatal(e)
	}
	tr := &quic.Transport{Conn: conn}
	tr.VerifySourceAddress = func(net.Addr) bool {
		callbacks.Add(1)
		r := false
		switch *policy {
		case "always":
			r = true
		case "static":
			r = !limiter.Allow()
		case "adaptive":
			r = mode.Load()
		}
		if r {
			retries.Add(1)
		}
		return r
	}
	tr.ConnContext = func(c context.Context, _ *quic.ClientInfo) (context.Context, error) {
		s := &attempt{}
		admitted.Add(1)
		pending.Add(1)
		go func() { <-c.Done(); s.once.Do(func() { pending.Add(-1); failed.Add(1) }) }()
		return context.WithValue(c, key{}, s), nil
	}
	tlsConf := &tls.Config{Certificates: []tls.Certificate{certificate()}, NextProtos: []string{"quic-lab-v1"}, MinVersion: tls.VersionTLS13, CurvePreferences: []tls.CurveID{tls.X25519}}
	listener, e := tr.ListenEarly(tlsConf, &quic.Config{Versions: []quic.Version{quic.Version1}, HandshakeIdleTimeout: *timeout, MaxIdleTimeout: 10 * time.Second, MaxIncomingStreams: 1, MaxIncomingUniStreams: -1})
	if e != nil {
		log.Fatal(e)
	}
	defer tr.Close()
	defer listener.Close()
	go func() {
		tick := time.NewTicker(time.Second)
		defer tick.Stop()
		var previous int64
		var ewma float64
		lastSwitch := time.Now().Add(-3 * time.Second)
		for {
			select {
			case <-ctx.Done():
				return
			case now := <-tick.C:
				n := callbacks.Load()
				ewma = .3*float64(n-previous) + .7*ewma
				previous = n
				if *policy == "adaptive" && now.Sub(lastSwitch) >= 3*time.Second {
					next := mode.Load()
					if !next && (ewma >= *threshold || pending.Load() >= *pendingHigh) {
						next = true
					}
					if next && ewma < *threshold*.5 && pending.Load() < *pendingHigh/2 {
						next = false
					}
					if next != mode.Load() {
						mode.Store(next)
						switches.Add(1)
						lastSwitch = now
					}
				}
				row := []string{fmt.Sprintf("%.6f", float64(now.UnixNano())/1e9), fmt.Sprint(n), fmt.Sprint(retries.Load()), fmt.Sprint(admitted.Load()), fmt.Sprint(pending.Load()), fmt.Sprint(completed.Load()), fmt.Sprint(failed.Load()), fmt.Sprint(rss()), fmt.Sprintf("%.3f", ewma), fmt.Sprint(mode.Load()), fmt.Sprint(switches.Load())}
				w.Write(row)
				w.Flush()
			}
		}
	}()
	log.Printf("ready %s policy=%s pid=%d", *addr, *policy, os.Getpid())
	go func() { <-ctx.Done(); listener.Close() }()
	for {
		c, e := listener.Accept(ctx)
		if e != nil {
			break
		}
		go func(c *quic.Conn) {
			select {
			case <-c.HandshakeComplete():
				s := c.Context().Value(key{}).(*attempt)
				s.once.Do(func() { pending.Add(-1); completed.Add(1) })
			case <-c.Context().Done():
				return
			}
			stream, e := c.AcceptStream(ctx)
			if e == nil {
				io.Copy(stream, stream)
				stream.Close()
			}
		}(c)
	}
}

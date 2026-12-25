# Keputusan Arah Riset Setelah Isolasi Fisik dan Decisive Test — 24 November 2026

## Keputusan Utama

**Hasil 143/144 run valid pada dua mesin fisik terpisah memberikan dasar empiris yang cukup untuk mengunci kontribusi paper gabungan (Empiris + Mekanisme Ringan Terarah):**

1. **Jangan lagi memposisikan proyek sebagai "Adaptive Retry generik" saja** (karena prior art sudah padat).
2. **Posisikan kontribusi paper pada dua pilar yang saling menguatkan dan telah terbukti secara eksperimental:**
   - **Pilar 1 (Temuan Empiris & Metodologis):** Membuktikan bagaimana testbed VM shared-host menyesatkan diagnosis bottleneck QUIC (`WritePacket` 55–57% di VM vs 13–14% di mesin fisik, sedangkan **X25519 TLS handshake 35–41%** adalah bottleneck sejati), serta mengkuantifikasi dilema A1 vs A2 dan keruntuhan fallback HTTP/2 di bawah RTT WAN 50 ms + loss 1%.
   - **Pilar 2 (Mekanisme *Pass-Through-Aware Adaptive Retry* + Analisis *Delayed-Feedback Pitfall*):** Menunjukkan bahwa pengendali berbasis EWMA/timeout mentah gagal akibat lag umpan balik (`adaptive` v1), sedangkan pengendali ringan berbasis **rasio instan *token pass-through* (`admit_rate / verify_rate`) dan laju penyelesaian** (`adaptive` v2) secara konsisten mencapai **CPU terendah di seluruh blok (8/8 blok gabungan LAN & WAN)** pada beban transisi `A1 → A2 → Flash`, memangkas Retry 56–57% vs `Always Retry`, dan menyelamatkan *Flash Crowd* WAN sebesar **+8,77 pp H3 ≤250 ms (−250,8 ms P95, 0 false-positive Retry)**.

## Alasan Berbasis Bukti

- **Mengapa tidak cukup hanya `Always Retry` (`retry2`)?** Pada A2 fisik 90–150/s, `retry2` menaikkan CPU (+2,24 hingga +2,63 core-s, 5/5 blok) dan pada *Flash Crowd* WAN (50 ms/1% loss) menjatuhkan H3 ≤250 ms menjadi 89,57% (P95 424,3 ms).
- **Mengapa tidak cukup hanya `Retry off` (`off2`)?** Pada transisi beban dengan fase A1, `off2` memboroskan +5,71 hingga +5,96 core-s CPU (+30% lebih boros daripada `adaptive` v2 di 8/8 blok).
- **Mengapa tidak cukup hanya `rate60` statis?** Pada transisi beban, `rate60` tetap memboroskan +3,63 hingga +3,95 core-s CPU lebih tinggi daripada `adaptive` v2 (8/8 blok) dan tetap mengirim Retry palsu pada *Flash Crowd* WAN (62 Retry, H3 ≤250 ms 96,17% vs `adaptive` v2 98,33% dengan 0 Retry).

## Pekerjaan Wajib Sebelum Submit Paper / Finalisasi SoW

1. **Uji ketahanan `adaptive` v2 pada skenario lawan yang lebih keras:**
   - Serangan **campuran simultan A1+A2 (50:50)** dan transisi balik **A2 → A1** (menguji *re-probe* 6 s).
   - **Kabel LAN (Ethernet)** jika tersedia untuk menghilangkan jitter sesaat Wi-Fi yang muncul di 1 blok `v2b04`.
   - **Multi-IP / NAT** serta *connection reuse* untuk mempersempit batas representativitas.
2. **Sahkan ruang lingkup revisi SoW** bersama kepala divisi/tim dengan melampirkan bukti isolasi fisik ini.
3. **Kunci 1 target konferensi internasional** (IEEE/ACM jaringan/keamanan, deadline ~2–4 bulan ke depan) dan mulai menulis draf paper dari hasil yang sudah terverifikasi ini.

Rujukan: [REPORT.md](REPORT.md) · [analysis_master.json](analysis_master.json) · [validation.json](validation.json).

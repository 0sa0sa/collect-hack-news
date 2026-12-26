package sae

// Added by the experiment (not part of vibe-supplicant): compares SAE
// (hunting and pecking, hash to element, commit, keys, confirm) with the
// Python reference in ref/ref.py ($CASES), and times hunt() for passwords
// whose first hit comes at counter 1 versus counter 4 or later.

import (
	"bytes"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net"
	"os"
	"sort"
	"strings"
	"testing"
	"time"

	"filippo.io/bigmod"
)

type extTally struct {
	Total    int      `json:"total"`
	Match    int      `json:"match"`
	Mismatch []string `json:"mismatch"`
}

type extCases struct {
	Cases struct {
		HNP []map[string]any `json:"sae_hnp"`
		H2E []map[string]any `json:"sae_h2e"`
	} `json:"cases"`
	Timing map[string][]map[string]any `json:"timing"`
}

func extLoad(t *testing.T) extCases {
	t.Helper()
	path := os.Getenv("CASES")
	if path == "" {
		t.Fatal("CASES is not set: the experiment harness must say where cases.json is")
	}
	b, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var c extCases
	if err := json.Unmarshal(b, &c); err != nil {
		t.Fatal(err)
	}
	return c
}

func extWrite(t *testing.T, name string, v any) {
	t.Helper()
	b, _ := json.MarshalIndent(v, "", " ")
	if run := os.Getenv("RUN"); run != "" {
		name = strings.Replace(name, ".json", "-run"+run+".json", 1)
	}
	if err := os.WriteFile(os.Getenv("RESULT_DIR")+"/"+name, b, 0o644); err != nil {
		t.Fatal(err)
	}
}

func extHex(t *testing.T, m map[string]any, k string) []byte {
	t.Helper()
	b, err := hex.DecodeString(m[k].(string))
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func TestVecCheckSAE(t *testing.T) {
	c := extLoad(t)
	tally := map[string]*extTally{}
	check := func(group, id string, got, want []byte) {
		if tally[group] == nil {
			tally[group] = &extTally{Mismatch: []string{}}
		}
		tl := tally[group]
		tl.Total++
		if bytes.Equal(got, want) {
			tl.Match++
			return
		}
		tl.Mismatch = append(tl.Mismatch, fmt.Sprintf("%s: got %x want %x", id, got, want))
		t.Errorf("MISMATCH %s %s", group, id)
	}
	scalar := func(m map[string]any, k string) *bigmod.Nat {
		n, err := bigmod.NewNat().SetBytes(extHex(t, m, k), modQ)
		if err != nil {
			t.Fatal(err)
		}
		return n
	}
	for i, cs := range c.Cases.HNP {
		id := fmt.Sprint(i)
		a, b := net.HardwareAddr(extHex(t, cs, "a")), net.HardwareAddr(extHex(t, cs, "b"))
		pwe, err := huntAndPeck(extHex(t, cs, "password"), a, b)
		if err != nil {
			t.Fatal(err)
		}
		check("hunting_and_pecking_pwe", id, pwe.Bytes()[1:], extHex(t, cs, "pwe"))
		sa := newSideWith(pwe, scalar(cs, "rand_a"), scalar(cs, "mask_a"))
		sb := newSideWith(pwe, scalar(cs, "rand_b"), scalar(cs, "mask_b"))
		if sa == nil || sb == nil {
			t.Fatalf("case %d: scalar out of range", i)
		}
		if err := sa.process(sb.own); err != nil {
			t.Fatal(err)
		}
		if err := sb.process(sa.own); err != nil {
			t.Fatal(err)
		}
		for name, s := range map[string]*side{"a": sa, "b": sb} {
			want := cs["side_"+name].(map[string]any)
			check("commit", id+name, s.own.bytes(), extHex(t, want, "commit"))
			check("kck", id+name, s.kck[:], extHex(t, want, "kck"))
			check("pmk", id+name, s.pmk[:], extHex(t, want, "pmk"))
			check("pmkid", id+name, s.pmkid[:], extHex(t, want, "pmkid"))
			check("confirm", id+name, s.ownConfirm(1), extHex(t, want, "confirm"))
		}
		check("peer_confirm_verifies", id, []byte(fmt.Sprint(sa.verifies(1, sb.ownConfirm(1)) && sb.verifies(1, sa.ownConfirm(1)))), []byte("true"))
	}
	for i, cs := range c.Cases.H2E {
		id := fmt.Sprint(i)
		pt, err := passwordPoint(extHex(t, cs, "ssid"), extHex(t, cs, "password"), extHex(t, cs, "identifier"))
		if err != nil {
			t.Fatal(err)
		}
		check("hash_to_element_pt", id, pt.Bytes()[1:], extHex(t, cs, "pt"))
		pwe, err := pweFromPT(pt, net.HardwareAddr(extHex(t, cs, "a")), net.HardwareAddr(extHex(t, cs, "b")))
		if err != nil {
			t.Fatal(err)
		}
		check("hash_to_element_pwe", id, pwe.Bytes()[1:], extHex(t, cs, "pwe"))
	}
	total, match := 0, 0
	names := make([]string, 0, len(tally))
	for k := range tally {
		names = append(names, k)
	}
	sort.Strings(names)
	for _, k := range names {
		tl := tally[k]
		total += tl.Total
		match += tl.Match
		t.Logf("%-26s %4d / %4d match", k, tl.Match, tl.Total)
		for _, m := range tl.Mismatch[:min(3, len(tl.Mismatch))] {
			t.Logf("    %s", m)
		}
	}
	t.Logf("sae: %d / %d match", match, total)
	extWrite(t, "sae.json", tally)
	if want := len(c.Cases.HNP)*(1+2*5+1) + 2*len(c.Cases.H2E); total != want || len(c.Cases.HNP) < 100 || len(c.Cases.H2E) < 100 {
		t.Fatalf("SANITY: checked %d values, want %d from >=100 cases each: wrong cases.json?", total, want)
	}
}

// earlyExitHunt is a deliberately leaky copy of hunt (positive control):
// the same work per counter, but it stops at the first hit.
func earlyExitHunt(password []byte, a, b net.HardwareAddr) (rounds int) {
	for rounds = 1; rounds <= 0xff; rounds++ {
		seed := h(maxMin(a, b), password, []byte{byte(rounds)})
		value := kdf(seed, "SAE Hunting and Pecking", modP.Nat().Bytes(modP), feLen)
		cand := reduce(value, modP)
		if subtle.ConstantTimeCompare(cand.Bytes(modP), value)&isSquare(curveY2(cand)) == 1 {
			return rounds
		}
	}
	return rounds
}

func TestVecCheckHuntTiming(t *testing.T) {
	c := extLoad(t)
	const reps = 21
	type pw struct {
		group     string
		first     int
		password  []byte
		a, b      net.HardwareAddr
		hunt, ctl []float64 // microseconds
	}
	var pws []*pw
	for _, group := range []string{"early", "late"} {
		for _, m := range c.Timing[group] {
			pws = append(pws, &pw{group: group, first: int(m["first"].(float64)), password: extHex(t, m, "password"),
				a: extHex(t, m, "a"), b: extHex(t, m, "b")})
		}
	}
	if len(pws) < 60 {
		t.Fatalf("SANITY: %d timing passwords, want 60", len(pws))
	}
	// Sanity: the reference's first counter is what the leaky copy finds.
	for _, p := range pws {
		if r := earlyExitHunt(p.password, p.a, p.b); r != p.first {
			t.Fatalf("SANITY: first hit at counter %d, reference says %d", r, p.first)
		}
	}
	for _, p := range pws[:5] { // warm-up
		hunt(p.password, p.a, p.b)
		earlyExitHunt(p.password, p.a, p.b)
	}
	// Interleaved: every repetition visits every password once, in both versions.
	for r := 0; r < reps; r++ {
		for _, p := range pws {
			start := time.Now()
			_, _, rounds, err := hunt(p.password, p.a, p.b)
			p.hunt = append(p.hunt, float64(time.Since(start).Nanoseconds())/1e3)
			if err != nil || rounds != minRounds {
				t.Fatalf("hunt: %d rounds, %v", rounds, err)
			}
			start = time.Now()
			earlyExitHunt(p.password, p.a, p.b)
			p.ctl = append(p.ctl, float64(time.Since(start).Nanoseconds())/1e3)
		}
	}
	median := func(xs []float64) float64 {
		s := append([]float64(nil), xs...)
		sort.Float64s(s)
		return (s[len(s)/2] + s[(len(s)-1)/2]) / 2
	}
	out := map[string]any{"reps": reps}
	perPW := []map[string]any{}
	for _, impl := range []string{"hunt", "early_exit_control"} {
		for _, group := range []string{"early", "late"} {
			var meds []float64
			for _, p := range pws {
				if p.group != group {
					continue
				}
				xs := p.hunt
				if impl != "hunt" {
					xs = p.ctl
				}
				meds = append(meds, median(xs))
			}
			sort.Float64s(meds)
			key := impl + "_" + group
			out[key] = map[string]float64{"median_us": median(meds), "min_us": meds[0], "max_us": meds[len(meds)-1], "n": float64(len(meds))}
			t.Logf("%-28s median %9.1f µs  min %9.1f  max %9.1f  (%d passwords x %d reps)", key, median(meds), meds[0], meds[len(meds)-1], len(meds), reps)
		}
	}
	for _, p := range pws {
		perPW = append(perPW, map[string]any{"group": p.group, "first": p.first, "hunt_us": median(p.hunt), "control_us": median(p.ctl)})
	}
	out["passwords"] = perPW
	g := func(k string) float64 { return out[k].(map[string]float64)["median_us"] }
	out["hunt_late_over_early"] = g("hunt_late") / g("hunt_early")
	out["control_late_over_early"] = g("early_exit_control_late") / g("early_exit_control_early")
	t.Logf("late/early ratio: hunt %.3f   early-exit control %.3f", out["hunt_late_over_early"], out["control_late_over_early"])
	extWrite(t, "hunt-timing.json", out)
	// Sanity: the measurement must be able to see a leak where there is one.
	if out["control_late_over_early"].(float64) < 2 {
		t.Fatalf("SANITY: the leaky control does not show a leak (ratio %.3f): the timing is not measuring hunt", out["control_late_over_early"])
	}
}

# Betting card rules (user-calibrated)

Apply on all future NFL/CFB cards unless the user overrides.
Derived from user direction + actual tickets (Sat 11/14 CFB, Sun 11/15 NFL).

## How the user actually bets (from ticket history)

### Markets they take (restored: pre–record-check form+allow era)
- **Team totals** first (FG and period): NO u6.5, ASU o20.5, LAC/IND/LV o14.5–15.5, ARI 1Q o2.5, ATL 1H o9.5
- **1Q / 1H totals** (team TT and period game totals): CIN/PIT 1H O24, EMU 1H o6.5, CMU/BUFF 1H O21.5, HOU 1H o13.5
- **1Q / 1H spreads** when the period margin log clears (e.g. JAX −3.5 1H) — **not** full-game spreads as the default card
- **Off default card:** full-game spreads, sides, and MLs. Full-game totals are back on the card for CBB and NFL (user 12/20).
- **Live heavily**: fav ML / spread when in control or coming back; **live dog ML** at big plus money
- Occasional **tight 2-leg 1Q parlays** on the same team (BYU 1Q o6.5 + BYU 1Q ML)
- Player props only if user asks — default **0.5U**

### Unit sizing (observed)
| Size | Pattern |
|------|---------|
| **~1U** | Standard ticket; most live MLs/spreads; soft leans |
| **~1.2–1.5U** | Clear spot / good price (ASU o20.5, live BAMA -10, TENN live +121) |
| **2U** | High conviction pregame (NO u6.5) or juicy live dog ML (CLE +400) |
| **3U** | Max when **recent form (e.g. last 6) + opponent allow** both smash and the number is right (LAC o15.5 style) |

Risk-to-win: often stake to win ~1U at minus juice (e.g. −141 → −1.41u risk); plus-money sized to win the stated units.

### What they optimize for
1. **Team-specific form** (season + last 6), not league averages
2. **Opponent allow** in the same market (matchup confirm)
3. **Live triggers** — don’t only build pregame; script live favs and live plus-money dogs
4. Willing to take a dog **over** early (ARI 1Q o2.5) or dog **under** (NO) when that team’s log says so
5. Juice preference still ~−140 for pregame; live and +EV dogs can bend that

## Selection rules going forward
1. **Team-specific first (pre–overall-record / form+allow era)** — primary signal is **L6 own form + L6 opp allow** (blend = average of the two) vs the number. Season log supports; **L10 hit-rate is graphic / secondary**, not the ranker. League/WF / “overall record” ledgers = footnote only — do not rebuild the card off walk-forward hit rates.
2. **Matchup confirm/conflict** on every lean — need **both** sides (own L6 **and** opp allow L6) clearing ~≥4/6, or skip. One-sided allow-only or form-only = kill / 1U max.
3. **Weather + injuries required on every card** (NFL and CFB) — pull before locking units; never skip.
   - **Priority order (hard):** (1) recent form + opp allow / trends the teams are putting up → pick the side; (2) **weather + most injuries** = size note; (3) **H2H sizing — required on every play before the card ships** (±0.5U / 1U cap / agree bump). Do **not** flip a clear L6 dual for H2H, rain, or non-QB headlines — except **script-mismatch** H2H (below).
   - **QB exception (hard kill):** if the **starting QB** for a ticket’s team has a **major injury** (OUT / doubtful / won’t play / sudden downgrade not already baked into the L6 log), **scrap the play** — no “slight discount,” no hoping the backup holds the script. Applies to that team’s TT / period TT / period side. Opp QB major injury can scrap tickets that need that offense to hit an over/total too.
   - If the backup has **already started the recent L6**, the log is the QB — don’t scrap just because the season-long starter is still listed out.
   - **Weather:** temp, wind, precip %, indoor/dome. Slight size haircut only; don’t reverse the ticket.
   - Re-check gameday if QB status was still pending — if he gets ruled out, kill live.
4. **Card structure** each slate (form+allow era):
   - Pregame: **team totals + 1Q/1H totals + 1Q/1H spreads** with units (dual confirm required)
   - **Weather + injuries** (required): note only; **slight** size bump/discount — do not flip a clear data lean
   - **Live scripts** (required): trailing/comeback fav ML or spread; live dog ML if price is huge
5. **Number shopping** — prefer softer TT/period numbers (15.5 > 16.5); size down if only the juiced alt exists.
   - **Hard:** pull **actual posted FG spread/total** (ESPN/books) before grading. Derive 1H ≈ half FG spread / ~half total; TT ≈ `(total − team_spread)/2`; 1Q ≈ ~¼ spread / ~22% total — then **confirm period/TT on the book**. Never invent −0.5 / o6.5 / o9.5 / u28.5 when the FG line says otherwise (e.g. BOIS −21 → 1H ≈ −10.5, not −0.5).
6. **No forced process tickets** the team log doesn’t support.
7. Light correlation OK if user-style (same-team 1Q over + 1Q ML parlay); don’t nest full-size FG TT + 1H TT on the same team.
8. **Default markets (user 12/20):** TT + period + **full-game totals** (CBB and NFL) using the venue-split blend method below. **No full-game spreads, sides, or MLs.**
   - **"Card for the day" = full slate.** When asked for the card, include every sport with lined games that day (NFL, CFB, CBB, soccer corners). Never ship a partial card. If a sport has no duals, say so explicitly.
9. **Systematic grade every game** (do not cherry-pick). For each matchup scan all of:
   - **1H game total** · **1Q game total**
   - **FG team total** · **1H team total** · **1Q team total** (both teams)
   - **1Q spread** · **1H spread** (both sides / common numbers)
   - **1Q moneyline** · **1H moneyline** (both teams)
   For CBB and NFL card selection, use "Preferred-slip selection" (rank by gap), not L10.
10. **No double-count / same-script stack:**
   - **Period ML and −0.5 are the same bet** (win the period ≈ cover −0.5). Pick **one** — never full-size both.
   - Same for **+0.5 dog vs period ML dog** if posted.
   - Card must show **diverse market types** every slate (totals + TTs + spreads), not a wall of only −0.5/ML.

## Public site / shared card (user 12/20)
- **No soccer on the public website or the shared daily card.** Soccer corners stay in the manual chat card only, and the scanner does not add soccer.

## Hard kills / don’t put on the card (user veto patterns)
- **Coin-flip form** — if season or last-6 is ~.500 vs the number **and** opp allow is also ~.500, **skip** (even as a “1U soft”). Example kill: **EMU FG o15.5** (5-3 / L6 3-3 / WMU allow 4-4).
- **1Q u0.5 blank fliers** — need a real blank streak + a D that actually zeros teams. Mid blank rate (e.g. 4-8) or logs with frequent 7s → **skip**. Example kill: **BALL 1Q u0.5** (4-8 blanks; L6 0/7/0/3/0/7).
- **Soft adds that nest** with a better ticket on the same team (e.g. FG over on top of a strong 1H over) — prefer the cleaner period/TT only.
- **Major QB injury** on the team the ticket needs — **scrap** (see QB exception above).
- Only recommend tickets where **recent form and/or opp allow clearly clear** the number — not “process adjacent” fluff.

## Unit sizing rules going forward
| Size | When |
|------|------|
| **3U** | Recent form clears number **and** opp allow strongly confirms **and** good number |
| **2U** | Strong pregame conviction (dead/hot team TT) **or** live dog ML at big plus money |
| **1.5U** | Clear team lean + matchup confirm |
| **1–1.2U** | Standard / live fav / one-sided lean while other team neutral |
| **Skip** | Coin flip, matchup conflict, or ugly pregame juice without edge |

### Venue-split blend method — CBB + NFL (restored user 12/20; the 12/2–12/12 CBB method, 29–14 +20.89u)
- **Venue splits:** away team = its last 6 **away** games; home team = its last 6 **home** games. Fall back to all-games L6 only if fewer than 4 venue games.
- **Team total:** own venue L6 scoring and opponent venue L6 allow both clear the TT at ≥4/6 (≥3/4 when n is 4–5), **and** blend gap clears the minimum. Blend = (own avg + opp allow avg) / 2; gap = blend vs TT on the play side.
- **Game total:** both teams' L6 game totals clear the line at ≥4/6 on the same side, **and** projected total gap clears the minimum. Projected total = away TT blend + home TT blend.
- **Minimum gap:** CBB TT ≥2.5 pts, CBB game total ≥3 pts. NFL TT ≥1.5 pts, NFL game total ≥2 pts.
- **Ranking and sizing:** see "Preferred-slip selection" below.
- NFL keeps the weather + injury pull and the QB hard kill. Don't stack a team's TT and the game total on the same scoring script at full size.

### Preferred-slip selection — what goes on the card (restored user 12/20; the 12/2–12/12 slip logic)
The scanner flags more plays than the card carries. Pick from it the way the 12/9 preferred slip was built (EIU/KC o143.5 2U · CBU o60.5 1.5U · WMU/MASS u144.5 1.5U):
1. **Hard skip** any game with a spread over 20 (CBB) — blowout noise.
2. **Pass** any play where either side is only 3/6 (e.g. "Mich u83 — own only 3/6"), even if the scanner lets it through.
3. **Rank by gap** (blend vs line), biggest first. Overs and unders both qualify; team totals and game totals both qualify.
4. **Size:** biggest-gap clean dual = **2U anchor** · clean dual (5/6+5/6, or 4/6+5/6 with a big gap) = **1.5U** · 4/6+4/6 with a smaller gap = **1U**.
5. **Card the top ~3–4 CBB and the top few NFL plays**, plus a tighter CBB-only slip of the top 3.
6. **Don't full-nest** a team total and the game total from the same game (e.g. "DUQ/RMU o132.5 1U or RMU o61 1U — not both").
7. Then apply the H2H size table, weather/injuries, and the QB kill.

### CBB / early season (user 12/2)
- **No early-season unit cap.** If L6 own + L6 allow both clear (~≥4/6) and the gap is real, size like NFL/CFB (**2U** duals, **2.5–3U** smash duals with big blend gap).
- Short sample (n≈6–8) is fine for dual sizing — do **not** haircut to 1.5U just because it’s November/December.
- Still skip coin / one-sided form-only or allow-only; sample length is not a reason to pass a true dual.
- **No FG spreads on CBB cards** by default (Dec 10 dual ATS backtest 36–37 / −4.27U Dec 2–10) unless user asks.

### NBA (user 12/11) — **off card**
- **Do not expand / do not card NBA** going forward unless the user explicitly asks.
- Nov 11–Dec 11 2026 form+allow dual backtest: FG TT only barely +EV overall, **normal-rest −2.82U**, edge concentrated in **B2B noise**; **1H TT −21.8U**. Rest/injury volatility kills a durable process.
- Stay on NFL / CFB / CBB / soccer.

### Soccer (user 12/10; **corners-only 12/13**)
- **On-card markets only:** **corners** — team corners and/or **game corners** (o/u).
- **Hard kill / off-card:** all soccer **goal** markets (team goal o/u, game goal totals, BTTS, MLs) — including former “preferred” goal overs. Still kill **team goal unders** (esp. **u1.5**).
- Same form+allow spine on corners (≥4/6 own corners + opp corners allow). H2H sizes units only (same table as other sports).
- Juice still ~−140; size down or skip −160+. Don’t invent corner lines — only card posted numbers.

## Anchors from this weekend
**NFL Sun 11/15 (user tickets):** NO u6.5 2U ✓ · ATL 1H o9.5 1U ✗ · SEA live ML 1U ✓ · ARI 1Q o2.5 1U ✓ · CLE live ML +400 2U ✓  
**CFB Sat 11/14:** ASU o20.5 · live favs (BAMA/TENN/MIA) · GT +3.5 · BYU 1Q 2-leg · live dog ML  
**Agreed locks:** CIN/PIT 1H O24 → **1U** · LAC TT o15.5 → **3U** (2U if only 16.5)  
**Tue 11/17 MAC:** EMU 1H o6.5 **2U** · M-OH FG o27.5 **1U** · ~~WMU u30.5~~ (killed — WMU L6 heated incl. 42 at AKR; L6 u30.5 3-3) · ~~BALL 1Q u0.5~~ · ~~EMU FG o15.5~~ (user veto / coin-flip)  
**Wed 11/18 MAC:** CMU/BUFF **1H O21.5 1.5U** · no TT duals (MASS cold vs soft AKR D; AKR dead vs soft MASS allow; BUFF o22.5 juiced/conflict) · team/game only (no props unless asked)  
**Thu 11/19:** RICE @ TEM — **1H O23.5/24.5 1.5U**; shop TEM/RICE **1H TT o6.5** if posted  
**TNF 11/19 IND@HOU:** **IND TT o15.5 3U** (blend ~22 + HOU allow soft) · **HOU 1H o13.5 1.5U** (L6 5-1) · skip HOU −12.5 · no nest with game over  
**Fri 11/20 CFB:** **ISU/UCF O48.5 2U** (proj ~56; both allows soft) · **BGSU/TOL 1H O24.5 1.5U** · shop DUKE/UCF/BGSU **1H TT o6.5/o9.5** · skip ORE (QB) · skip UNM/WYO O (UNM D + L6 game unders fight)  
**Sun 11/22 NFL (period logic):** Early — **PIT/PHI 1H O19 2U** · **BAL/CAR 1H O22 2U** · **DAL/TEN 1H U27.5 2U** · **BUF 1H TT o9.5 2U** · **KC/ARI 1H O20.5 1.5U** · skip big 1H spreads (BUF −10 / KC −9.5 don’t cover). Late — **LV o14.5 3U** · **SF/MIN 1H U23.5 2U** · **JAX 1H o9.5 1.5U** · **JAX −3.5 1H 1.5U**  
**Tue 11/24 MAC (weather+injury locked in):** **M-OH o19.5 1.5U** (+ optional **M-OH 1H o9.5 1U**); skip M-OH/WMU O45.5 / 1H O23.5 after Bellisari (4th-string QB) + cold calm ~32°F + M-OH D lockdown; **pass entire KENT@EMU** (Kim unlikely + coin blends + cold). **Rule add:** always pull weather + injuries going forward.

## Player props (same logic, def matchup drives size)

Same spine as team bets: **player recent form + opponent defensive ranking/allow in that category**.  
Not league averages; not “he’s due.”

### Prop selection
1. **Player log** — last 6 / season vs the number (recs, rec yds, rush att, pass+rush, etc.).
2. **Defensive matchup** — how that defense ranks / allows in the **same** stat (e.g. TE targets allowed, WR1/slot yds, RB attempts to committee backs, pass yards allowed).
3. **Confirm** = soft/mid D or usage bump · **Conflict** = top-tier D vs that position/stat → kill or 0.5U max.
4. Juice still ~−140 for pregame props unless plus-money.
5. Props are **satellite** to the main team ticket — don’t let props outsize the core play unless the matchup is elite.

### Prop unit sizing (def ranking / matchup based)
| Size | When |
|------|------|
| **0.5U** | Default prop size. Decent player form **or** soft-mid def matchup, but not both elite. Role/committee noise (e.g. Hill rush att). |
| **1U** | Clear player form **and** clearly soft def rank/allow in that category. |
| **1.5U+** | Rare — elite usage + bottom-tier def in that exact market + good number. Still below a 3U team-total smash unless user pushes. |
| **Skip** | Coin-flip player log, tough def rank (top ~10 vs that position), or juiced alt. |

### MNF 11/16 prop grade (user tickets)
| Bet | U | Result | Read |
|-----|---|--------|------|
| **LAC o15.5** | **3** | ✓ | Core team play (form + BAL allow) — not a prop |
| Andrews o2.5 rec | 0.5 | ✓ | Volume TE vs soft-mid LAC TE matchup → correct **0.5** |
| Bateman o20.5 rec yds | 0.5 | ✓ | Low bar + matchup → **0.5** |
| Hill u4.5 rush att | 0.5 | ✓ | Committee / script under → **0.5** |
| Herbert o223.5 P+R | ~1 | ✗ | Bigger prop without elite def-allow confirm → should stay **0.5** or skip if BAL pass D is stout |
| BAL live +120 | 1 | ✗ | Live script OK; game went LAC |

**Rule:** props default **0.5U**; only bump when **def ranking/matchup is clearly in your favor** in that exact market.

## Presentation
- Lead with **bet + units**
- Show **team log + opp allow** for each (for props: **player log + def rank/allow**)
- **Hard (user 12/11):** every play blurb must include **recent historical data** — L6 (or L5) results vs the number (scores / margins / corners), **hit rate ✓/✕**, and the matchup allow side’s L6. Don’t ship thesis-only cards.
- **H2H (user 12/11, hard 12/12):** **always apply before shipping any card.** Pull recent head-to-head for **every** recommended play (same matchup within ~**2–3 seasons** / last **2–4 meetings**). Cite scores vs the market in the blurb. If no usable H2H (n&lt;2 / too old / never played), say **“no H2H”** and leave size on L6 — do **not** skip the check. **Never ship L6-only units** and add H2H later as an afterthought (DEN o22.5 lesson: 0/3 H2H fight must cap before the card goes out).

### H2H influence on units (user 12/11 — calibrated; **mandatory every card**)
**Spine stays L6 dual.** H2H does not pick the side unless script-mismatch applies. **Process order (hard):** (1) L6 dual picks side → (2) weather/injuries size note → (3) **H2H size table** → (4) ship. Cards are not final until step 3 is done.

**Eligible H2H sample:** last **2–4** meetings in the **same market** (total / TT / corners / 1H). Need ≥2 games. Older than ~3 seasons → ignore.

| H2H vs L6 dual | Action |
|----------------|--------|
| **Agree** (≥2/3 with the play) and **n≥3** meetings | **+0.5U** bump (cap: still one 2U+ slot per slate). n=2 agree → cite only, **no bump** |
| **Mixed** (≈.500) or n=1 only | **No change** — cite in blurb |
| **Fight** (≤1/3 with the play), n≥2 | **−0.5U** discount |
| **Strong fight** (0/3 or 0/4) | Cap **1U** max (or skip if dual was already soft / juice bad) |

**Script-mismatch exception (extra H2H weight):** when L6 opponents are a **different game model** than this matchup — e.g. Army–Navy / service rivalry, relegation six-pointer, after long travel novelty — and H2H fights the dual: treat as **strong fight** (cap 1U or skip) even if L6 is clean. Don’t let AAC/FBS track meets overwrite a rivalry total script.

**Never:** flip a dual to the other side on H2H alone · use H2H as a substitute for a failed dual · bump past 2U from H2H agree alone · **publish a card before H2H sizing**.
- **Every recommended play gets a graphic** in Trend Analysis style: recent-form % · H2H/location splits when available · **L10 hit timeline (oldest ← → newest on the right)** · gamelog table with ✓/✕ (most recent at **top** of table).
- **Dual-side card:** play side + **opponent inverse** of the same market. **Both sides use ✓ = supports the play.** Play side: ✓ = that team covered. Inverse side: ✓ = opponent **failed** to cover the other side (e.g. LOU −0.5 ✓ when LOU won Q1; UK panel ✓ when UK did **not** cover +0.5). Dual confirm when both sides show strong ✓ rates.
- Always include **weather + injuries** for every game on the slate (and how they move size/side)
- Always include **live scripts**
- Keep kills short
- Separate **core team ticket** from **0.5U prop satellites**

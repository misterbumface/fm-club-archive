# Club Vision: board and supporter objectives in the save

Found 22 Nov 2026 with two saves one edit apart (`Vision-A`, `Vision-B`, 27 Jun 2064): in B the in-game editor removed
Chelsea's supporter objective "Get the better of our rivals Millwall if we happen to play against them" and the board
objective "Maximum one-year contracts for players over the age of 34". Only `manager_manager.dat` changed (70 bytes
shorter); `humans.dat` +20 bytes (the editor's use), `game_info.dat` and `memory_pools.dat` a few bytes.

## Where

`manager_manager.dat`: about 6 500 objective records in 78 groups. Chelsea's list starts at byte 245 619 in Vision-A
with a u16 count (0x34 = 52 in A, 0x32 = 50 in B), just after `b0 42 10 08 01 05 9f 01 00 00 9a 1a 10 08`. Which club
or manager each list belongs to is not decoded yet (the club's uid and save index are not near the start).

## A record (35 bytes, simple form)

```
00 06 KK 00 SS 01 00 6c 07  PPPPPPPP  FF II  01 CC CC  01 RR RR 00 TT  DDDDDDDD  01 00 6c 07  NNNNNNNN
```

- `KK`: 01 board, 02 supporters.
- `PPPPPPPP` (i32): -1 for most; other values not understood yet (2790 on the Millwall objective).
- `CC CC`: the type (low byte) and the importance (high byte): see below.
- `RR RR` (u16): the club the objective names, as its save club index + 1 (the same as the club rivals list):
  0x1d6 = 470 Millwall (469), 0x200 Tottenham (511), 0x206 West Ham (517), 0x1cc Liverpool (459), 0x183 Arsenal (386).
  `ff ff 7f ff` when it names no club.
- `DDDDDDDD`: a date (the same encoding as elsewhere: `2f 23 0f 08`, `9a 1a 10 08`...), probably when it was set.
- `NNNNNNNN` (i32): the number in the text (34, 4, 32...), -1 when none.
- `FF II`: two bytes before the code (00 02, 01 00, 01 04...): not mapped (not the status: see below).

Longer records (`00 06 01 00 00 01 00 6c 07 ... 01 07 01 04 ...`) hold sub-lists with competition-like numbers
(`98 02`, `99 02`, `7f 02`, `07 00`) and season dates: probably the 5-year plan and the competition objectives.

## The owner

Each list starts `01 05 OO OO 00 00 DDDDDDDD NN` then its first record: `OO OO` is the club's save index + 1 (Chelsea
0x19f = 415, index 414), `NN` the record count (Chelsea 52, Arsenal 27, Aston Villa 33). 451 clubs have a list.

## The code: type (low byte) and importance (high byte)

The u16 "code" is two fields. The high byte is the importance, 0-10: 1-3 Favored, 4-6 Preferred, 7-9 Desired,
10 Required (all of Chelsea's, Arsenal's and Aston Villa's simple records agree with the screens). The low byte is the
type; the same type can be a board or a supporter objective (`KK`). Mapped from the three clubs' editor lists:

| type | text | value |
|---|---|---|
| 2c | Work within payroll budget | |
| 2d | Sign players to sell for a profit | |
| 2e | Spend the original transfer budget | |
| 3c / 3d / 3e | Maintain the club's status as the most reputable team in England / in Europe / the biggest team in the world | (s13; the "club" field is not a club here) |
| 40 | Grow the club's reputation | |
| 51 | Maximum one-year contracts for players over the age of N | N |
| 52 | Maximum two-year contracts for players over the age of N | N |
| 53 | Maximum three-year contracts for players over the age of N | N |
| 54 | Minimum N-year contracts for first-team players | N |
| 5e | Recoup funds through player sales | |
| 66 | Sign players from the lower levels of the domestic game | |
| 67 | Sign high-reputation players | |
| 68 | Sign players under the age of N for the first team | N |
| 69 | Sign players under the age of N for the future | N |
| 78 | Develop players using the club's youth system | |
| 7a | Maintain the named league’s best youth system | |
| 79 / 7b | Maintain the best youth system in the country / in the world | |
| 96 | Play attacking soccer | |
| 98 | Play possession soccer | |
| 9a | Make the most of set pieces | |
| 9b | Play entertaining soccer | |
| 9d | Play high-tempo pressing soccer | |
| b4 | Get the better of our rivals X | club |
| b5 | Get the better of our rivals X if we happen to play against them | club |
| b6 | Be competitive against X | club |
| b7 | Be competitive against X if we happen to play against them | club |
| b8 | Finish above X in the league | club |
| b9 | Maintain a higher reputation than X | club |
| 2b | Sign young players to develop for profit | (a hidden amount: 95 000 000) |
| 55 | Sell players before buying | |
| 6b | Do not sign players over the age of N | N |
| 97 | Play defensively solid football | |
| 99 | Play direct football | |
| 9c | Play counter-attacking football | |
| aa | Build a new stadium | |
| ab | Expand stadium | |
| 2a | Increase commercial revenue | (a hidden amount: Plymouth 61 502 139) |
| 5f | Negative transfer budget business model | |
| 64 | Sign players of the club's own country (Bayern's screen: "Sign German players") | (no nation in the record) |

Added from the Watford, Burnley, C. Leonesa, Manchester United, Real Madrid and Fulham lists (22 Nov 2026). Then Bayern, FC
Utrecht, Plymouth and Lincoln. Originally unknown in Vision-A: 7 of 5 099: 56 (Athletic Bilbao's board,
confirmed Basque signing rule), 7a (2), 66, 5e, 7c, 7d.

## Dated objectives and standing policies (12 Dec 2026)

The reader uses a deadline year other than 1900 to identify a dated target. Check the deadline
before choosing between `TARGET_TEXTS` and `OBJECTIVE_TEXTS`. Only codes in `NAMES_A_COMPETITION`
use bytes 19–20 as a competition key. The signed value at bytes 31–34 depends on the code.

The 12 December scan found 345 previously unnamed dated cores. The reader now covers
306 of them. The 39 remaining include eight European examples of 0C.
On 1 November 2064, Athletic Bilbao’s Board Culture shows “Cannot sign non-Basque players”
as a locked Club Rule in force. The editor omits it from removable objectives. Standing 56
has weight 10. The writer labels it Club Rule and gives no performance verdict.

Ajax’s 2064/65 editor lists “Become the most reputable team in Holland” alongside both
standing and current-season reputation growth (40 and 3F). Dated 3C is due 6 June 2065.
The reader uses “in the country” across nations. Standing 3C keeps “Maintain”.

Counts include past seasons. A deadline alone cannot establish whether the game shows a row.

Barrow's 2064/65 board screen shows both competition targets below as Required. Its supporter
editor menu lists five standing objectives only. The save has a matching supporter 1D core,
but the menu does not verify its wording. The screen does not establish a league cutoff.

On 1 November 2064, five Austrian clubs show four different league objectives for 2065/66.
All three lists match their declared counts and have just one league target due in 2065
and no board target due in 2066. Each league record was set on 26 July 2064.

| Club | Code | League / value | Deadline | 2065/66 plan |
|---|---|---|---|---|
| TSV Hartberg | 25 | 293 / 8 | 27 May 2065 | Continue to avoid finishing bottom of the Premier Division |
| Rapid Vienna | 1E | 293 / 5 | 29 May 2065 | Continue to be competitive in the Premier Division |
| LASK | 26 | 293 / 2 | 27 May 2065 | Maintain a Premier Division top three finish |
| SCR Altach | 1E | 293 / 3 | 27 May 2065 | Continue to be competitive in the Premier Division |
| Wolfsberger AC | 1D | 293 / 11 | 27 May 2065 | Attempt to avoid relegation from the Premier Division |

Altach and Rapid give identical wording for both observed 1E values. Wolfsberger’s
2065/66 line exactly matches the existing 1D label for its 2064/65 league record.
Its separate 21 record refers to the Austrian FA Cup (297). This comparison supports
continuity in one known case. It cannot establish that all objectives carry forward
unchanged. A 2064/65 league row for 1E would settle the wording.

Hartberg agrees with Argeş despite different values. LASK agrees with Dinamo. Rapid
and Hartberg share the same cup target (0A, 297 / 3), isolating the league difference.
The reader preserves the competition key for 1E. All four examples name league 293.
Rapid, Austria Vienna and Ried carry 5, while Altach carries 3. The next-season language
is evidence for the meaning, but does not establish exact current-season labels or cutoffs.

The 2065/66 Liga II comparison separates two likely objectives. The purple crop attributed
to Argeş says “Continue to avoid finishing bottom of the Liga II”. Botoşani’s plan says
“Maintain a Liga II top six finish”. Both clubs share cup record 21 (950 / 6). Their league
records differ, 25 (345 / 9) and 26 (345 / 5) respectively. Neither list has a 2066 deadline.
The later wording supports avoiding last place and a top-six finish respectively. It does
not prove either earlier cutoff. Rafaela also has 26 with value 5 and a later top-six line.

The reader now preserves the competition reference for dated 25. All nine cases use keys
122, 123, 293 or 345, each also seen with league targets 20 and 24. No new text is imported.

Dinamo Bucureşti, 1 November 2064. All 19 records match the declared count. Current Season
shows the wage budget (2C) and “Build a new stadium” (AA, Club Plan, In progress).
It omits both board targets due 1 June 2065, league 26 (947 / 2) and cup 0A (950 / 3).
The 2065/66 tab says “Maintain a SuperLiga top three finish”. No separate board record
is due that season. This supports a top-three interpretation of 947 / 2, consistent with
Parma’s 23 / 2, but cannot establish the previous season’s cutoff. Leave 947 / 2 unmapped.
The same pair occurs at Universitatea Craiova. Do not count the later tab as another record.

On 1 November 2064, FC Argeş and AFC Botoşani each have ten records matching the declared
count. Both lists end with two board records due 28 May 2065. Argeş has 25 (raw reference
345, value 9) and Botoşani has 26 (345, value 5). Both then have the known 21 (950, value 6).
Neither Current Season nor Remove Board Objective shows either dated row. Each plan shows
the wage budget, which both menus omit. Argeş also has three contract policies in both views.
The media predictions of 10th and 4th cannot establish the target wording or cutoff.
Keep both Romanian cases unresolved.

FK Austria Vienna's 2064/65 screen shows exactly the three standing board policies (2C, 40,
51 with age 32). It omits all three board cores due 4 June 2065, including known code 0A
(297 / 3), 0C (2943 / 6) and 1E (293 / 5). All 11 cores fit the header count. The reason
for the omission is unknown. Do not infer the meaning of 1E or a round from this screen.

On 1 November 2064, Vienna’s Remove Board Objective menu listed only reputation growth
and the over-32 contract policy. It omitted even the wage budget visible in the plan.
Absence from the menu cannot establish whether a record is active.

On 1 November 2064, Crotone’s editor lists 5E first among removable board policies,
followed by possession, set pieces and a new stadium. The label is “Recoup funds through player sales”.
Cádiz’s fourth removable standing policy confirms 7A means “Maintain” for the league’s best
youth system. Use saved competition 6023 (Spanish Federation 1B), even though the club header
shows 1A. Sporting Gijón’s record resolves to 52 (Second Division). Dated 7A still says “Develop”.

Villarreal B’s first five Board Culture rows match 98, 9D, 9A, 97 and 9B in order. The next
two rows are “Develop players for the main club” and “Give playing time to first team players”.
Their likely order is 7C then 7D. The cores differ only in the code. Both have importance 10,
the same date and no reference. Neither appears in the removal menu. Keep the individual
assignments provisional until another example distinguishes them.

Atlético de Rafaela, 1 November 2064. The seven removable board policies follow the saved
order 51, 52, 6B, 53, 78, 97, 66. Board Culture confirms the final entry as “Sign players
from the lower levels of the domestic game”, Favoured (3). The 2066 plan says to maintain
a top-six finish, without a separate 2066 board record. The current tab omits the 26
target due 18 December 2064 (122 / 5). A top-six finish is plausible but unverified.

Genoa’s 2064/65 tooltip confirms “Reach the Coppa Italia proper” (0C, 652 / 6).
The eight European examples also carry 6, but their wording remains open.
Parma’s 2064/65 board shows the same Serie B top-three requirement as Sampdoria.
The earlier save carries 26 with value 2 for Parma and 3 for Sampdoria. Neither club’s
editor list exposed that current-season target. The screens followed manager appointments,
so we cannot establish whether the stored values changed. Only Serie B uses this mapping.
Do not infer a general position formula from either example.

Sampdoria’s dated and standing targets need separate checks. The
supporter screen after appointment asks for promotion instead, so it cannot confirm the
earlier supporter record. The editor lists two 2066/67 targets in save order, 7A for
Serie B’s best youth system (23) and 10 for automatic promotion to Serie A (22).
The appointed manager sees only promotion on that tab. Cádiz later confirmed the standing 7A policy.

Boreham Wood’s board on 1 November 2064 shows two Required targets for the Sky Bet Championship.
The 2065/66 tooltip confirms promotion (03, reference 8, value 2) without specifying automatic
promotion. The 2066/67 tooltip confirms remaining in the division (0F, reference 8, value 20).
Neither tooltip gives a finishing position. The 2065/66 screen omits a separate 07 record
for league 9 set in 2061. The board reports a takeover and a changed plan, but the reason
for this specific omission is unknown.

Southampton’s 2065/66 board confirms 79 (national youth system). Its 2066/67 board confirms
7B (world youth system) and 04 (become recognised as the 'best of the rest'). The 2068/69
board confirms 05 (challenge for the Premier Division title). Both youth targets show
Required at 9. Apply this display exception only to these dated codes and preserve raw weights.
The two league records share reference 7 and value 1. No position cutoff follows from this.
The 2067/68 line about working towards a title challenge has no separate dated record.

The table gives raw reference / signed value. Codes 03, 04, 05, 0F, 79, 7A, 7B, 1D, the two domestic cases of 0C and Serie B cases of 26
have screen evidence. All other suggestions are hypotheses.

| Dated code | Count | Label or hypothesis | Evidence and status |
|---|---:|---|---|
| 79 | 31 | Develop the best youth system in the country | Documented Newcastle board screen, 2065/66, Preferred. The new save matches reference 139, importance 6 and deadline 22 May 2066. Implemented. Eight undated policies retain “Maintain”. |
| 0C | 74 | Reach the competition proper | Barrow FA Cup 664 / 8 and Genoa Coppa Italia 652 / 6, 2064/65. 66 matches, eight open. |
| 1D | 64 | Attempt to avoid relegation from the competition | Barrow board 2064/65, Vanarama National 150 / 20. Unlike 24, this asks for an attempt. |
| 0F | 32 | Remain in the division | Boreham Wood board 2066/67, Championship 8 / 20, Required. |
| 04 | 28 | Become recognised as the 'best of the rest' | Southampton board 2066/67, Preferred, 7 / 1. |
| 03 | 25 | Win promotion to the division | Boreham Wood board 2065/66, Championship 8 / 2, Required. |
| 05 | 24 | Challenge for the Premier Division title | Southampton board 2068/69, Required, 7 / 1. Same pair as 04, different code. |
| 26 | 22 | Finish in the top three in Serie B | Sampdoria 23 / 3 and Parma 23 / 2, 2064/65. Six matches, 16 open. |
| 7A | 15 | Develop the league’s best youth system | Sampdoria board editor 2066/67, 23 / −1. |
| 3C | 11 | Become the most reputable team in the country | Ajax board 2064/65, 158 / −1. |
| 25 | 9 | Possibly avoid finishing bottom | Argeş 345 / 9 and Hartberg 293 / 8, later plans only. |
| 1E | 4 | Possibly be competitive in the league | Rapid Vienna 293 / 5 and Altach 293 / 3, later plans only. |
| 7B | 4 | Develop the best youth system in the world | Southampton board 2066/67, Required, 65535 / −1. |
| 3D | 1 | Possibly continental reputation | Historical supporter core due July 2027. Santos attribution uncertain, 54 cores for 15 declared. |
| 3E | 1 | Possibly worldwide reputation | Juventus supporter core due July 2027. Historical only. |

Two standing policies remain without confirmed individual labels. All are board records.

| Policy | Club | Status |
|---|---|---|
| 7C | Villarreal B | Likely player development for the main club, entry 11 |
| 7D | Villarreal B | Likely playing time for first team players, entry 12 |

## Still to do

1. Check the remaining labels, active records, extra cores, importance 9, minimum rounds and league cutoffs.
2. The status of each objective (On Course, Delighted, Reserving Judgment, Not Judging, Disappointed, Pleased, Very
   Pleased): no byte of the simple records differs between Chelsea's "Very Pleased", "Delighted" and "Disappointed"
   supporter objectives, so it is stored elsewhere or worked out by the game when it shows the screen.
3. Board and supporter overall confidence ("very pleased", grade B).

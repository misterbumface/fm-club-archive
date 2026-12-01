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
| 67 | Sign high-reputation players | |
| 68 | Sign players under the age of N for the first team | N |
| 69 | Sign players under the age of N for the future | N |
| 78 | Develop players using the club's youth system | |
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
Utrecht, Plymouth and Lincoln. Still unknown in Vision-A: 7 of 5 099: 56 (Athletic Bilbao's board,
Required, and not in the editor's list: probably its Basque-only signing policy), 7a (2), 66, 5e, 7c, 7d.

The season objectives (Win the UEFA Champions League, Qualify for the UEFA Europa League (2065/66), Win a domestic cup,
the 5-year plan) are the long records with competition numbers; not decoded yet.

## Still to do

1. The long records: season and 5-year-plan objectives.
2. The status of each objective (On Course, Delighted, Reserving Judgment, Not Judging, Disappointed, Pleased, Very
   Pleased): no byte of the simple records differs between Chelsea's "Very Pleased", "Delighted" and "Disappointed"
   supporter objectives, so it is stored elsewhere or worked out by the game when it shows the screen.
3. Board and supporter overall confidence ("very pleased", grade B).

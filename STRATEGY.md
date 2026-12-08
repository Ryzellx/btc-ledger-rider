# Strategy: defensive trend rider

## The game

The bot starts with 1.0 BTC of paper money and answers one decision per
15-minute candle for ETH, SOL and RAY, each quoted in BTC. Every trade pays a
0.3% fee and fills at the *next* candle's open. The score is

    score = final_BTC x (1 - worst_drawdown)

so a trade must earn more than it risks giving back. On 15-minute candles the
fee plus the one-candle fill lag make fast momentum-chasing a loser: the
kit's momentum baseline (buy every up candle, sell every down candle) scores
~0.62 on the practice window (1–4 Dec 2026) after 440 trades. The winning
shape is therefore the opposite of busy: few trades, confirmed trends only,
and a planned exit before entering.

## Rules

Per asset, the bot tracks a fast EMA (6 steps = 1.5 h) and a slow EMA
(24 steps = 6 h) of the BTC-quoted closes, plus the 16-step (4 h) return.

**Enter** (once per asset, 33% of total holdings) only when all of these hold:

- fast EMA above slow EMA, and the close above the fast EMA;
- the 16-step return is above +0.5%;
- the asset has not been entered before, and at least 8 steps have passed
  since any exit;
- it is not the last 12 steps of the window (an entry that late cannot pay
  back its 0.6% round-trip fee).

Three assets x 33% puts ~99% of holdings to work when all three trends
confirm, while each asset is entered on its own signal, so entries stagger.

**Exit** (sell 100% of the position) when either happens:

- the close falls 5% under the highest close since entry (trailing stop);
- the fast EMA falls 1% under the slow EMA (strong reversal).

There is **no re-entry** after an exit: re-entering after a stop-out is how
trend bots churn themselves to death on whipsaws.

**Fills.** An order decided on an asset's line fills at that asset's next
candle open, so the bot records each pending order and marks the position
held only when the next line for that asset closes exactly one step later.
If the next line comes later (a missing candle), the order was rejected and
nothing changed. The bot never opens a position it does not hold, and it
never needs to know its BTC balance: one 33% entry per asset can never exceed
the starting 1 BTC.

## What the numbers say (practice window, 1–4 Dec 2026, exact replay)

| bot | score | final BTC | worst drawdown | trades |
| --- | --- | --- | --- | --- |
| hold (no trades) | 1.0000 | 1.0000 | 0.00% | 0 |
| kit momentum baseline | 0.6209 | 0.7880 | 21.20% | 440 |
| buy & hold 33% each | 1.0544 | 1.0809 | 2.45% | 3 |
| **this bot** | **1.0583** | **1.0850** | **2.46%** | **3** |

The practice window was an alt-outperformance window (ETH/SOL/RAY gained
7–10% against BTC). To check the bot is not just a disguised buy-and-hold,
it was also run on synthetic stress windows built from the same candles:

| window | this bot | buy & hold 33% |
| --- | --- | --- |
| mirrored (alts fall ~7–10%) | 0.9405 | 0.8103 |
| flattened (0.3x drift) | 1.0130 | 1.0107 |
| V-shaped (down then up) | 1.0177 | 1.0510 |
| Λ-shaped (up then down) | 0.9378 | 0.8207 |
| choppy (alternating 24-step blocks) | 0.9470 | 0.9458 |

The bot beats buy-and-hold everywhere except the V-shape (where buy-and-hold
wins by riding the whole recovery, and this bot sits out after its stop-out)
and roughly ties it in chop. Its worst case across all six windows is 0.938
against 0.811 for buy-and-hold, with the same upside in the rising window.

## Determinism

Pure Python standard library, no randomness, no clock, no network. The same
candles always give the same decisions, so the two grading runs agree.

## Limits of the approach

- The bot cannot know the final window's regime; it bets that confirmed
  trends persist for a few hours and that a 5% trailing stop caps the damage
  when they do not.
- In a sharp V-shaped recovery it will miss the second leg, because it never
  re-enters an asset it exited.
- It holds at most three positions and trades at most a handful of times, so
  if the final window is flat it scores barely above 1.0.

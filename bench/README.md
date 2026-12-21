# Run it on yourself

How well can any predictor guess what **you** will pick? This kit holds the questions, the two
file formats and the scorer. It does not include a window to click in, and it calls no model.

Needs Python 3.8 or newer. **Standard library only** (no numpy, nothing to install).

## What is here

| Path | What it is |
|---|---|
| `forks/forks.json` | 48 forks for a made-up app, "Acme Tasks" |
| `forks/f01/o1.html` ... | one standalone page per option |
| `forks/key.json` | which look each fork varies, and each option's value. **Do not show this to a predictor.** |
| `forks/plan.txt` | the draw, readable |
| `draw.py`, `build.py` | the seeded draw (seed inside `draw.py`) and the page writer |
| `check.py` | checks the committed forks |
| `score.py` | the scorer |
| `selftest.py` | checks the scorer with made-up people |
| `PICTURES.md`, `pictures/` | how the pages look at laptop and phone width |

8 kinds of screen piece (button, empty state, form field, message or toast, nav item, page title
or header, stat card, table row), 6 forks each. A fork is one question with 2, 3 or 4 options
(16 forks of each). The options of a fork differ on **one look only**: color, corners, spacing,
edge, depth, weight, icon, badge or words. A "words" fork changes tone only: every option states the
same facts. About half of a kind's later forks reuse a look
that kind already asked about, so there is something to learn. Pages are drawn for a 1280 by 800
view. `PICTURES.md` shows one page of each kind at 1440 and 375 wide; the layout of the other
pages was not checked. The draw is random, so the looks are not asked equally often (`forks/plan.txt` lists them).

Show each option as large as you can. As small cards on a laptop screen, fine differences (a thin
edge, a little more spacing) get hard to see. Text size is left out as a look for that reason.

## How to run a test

1. Answer the forks one at a time and save `clicks.jsonl`. Show `question` and the option pages.
2. For each predictor, save `predictions.jsonl`.
3. Score:

```
python3 bench/score.py --clicks clicks.jsonl --pred mine=mine.jsonl --pred other=other.jsonl --out results
```

**The one rule that keeps it honest:** a predictor must guess a fork **before** it is told your
pick for that fork. It may use your picks on earlier forks. The scorer cannot check this.

Ask the forks in the order of `forks.json`, or any order you like, but give every predictor the
same order you answered in.

## `clicks.jsonl`

One JSON line per fork you answered, **in the order you answered**.

```
{"fork_id": "f01", "chosen": 1, "ms_to_pick": 3400}
{"fork_id": "f02", "chosen": null, "ms_to_pick": 5100}
```

- `fork_id`: the `id` in `forks.json`. Each fork once at most.
- `chosen`: the option's position in that fork's `options` list, **starting at 0** (`o1.html` is 0).
  `null` means "none of these".
- `ms_to_pick`: milliseconds from seeing the options to choosing. The scorer checks it is not
  negative and does not otherwise use it. It may be left out.

If a window shows the options in a shuffled order, convert back to the `forks.json` position
before saving.

## `predictions.jsonl`

One JSON line per fork the predictor guessed. Order does not matter.

```
{"fork_id": "f01", "guess": 1, "confidence": 0.62, "top2": [1, 0]}
```

- `guess`: an option position, starting at 0.
- `confidence`: 0 to 1, how sure it is of the guess.
- `top2` (optional): two different positions, one of which is the guess.

A file with an unknown fork, a repeated fork, or a number out of range is refused, and nothing
is written. If the `--out` folder already holds a `scoreboard.txt` from an earlier run, it is left
as it was and the error says it is not the result of this run.

## What you get

`scoreboard.txt`, in plain words, for each predictor:

- right out of N, with a 90 percent bootstrap range;
- whether that is clearly better than blind guessing on these forks (exact odds);
- how often it was right when it said confidence 0.9 or more, and on how many forks;
- how often your pick was in its top two (compare with the two-guess blind line: on a
  2-option fork two guesses are always right);
- for every two predictors: the difference fork by fork, its 90 percent range and a sign test.

`chart.csv`: one row per scored fork in the order you answered:
`step, fork_id, blind_line, <one column per predictor>`. Each number is the hit rate **so far**
(0 to 1), so plotting it draws the learning curve.

Counting rules: "none of these" answers are not scored. A scored fork with no prediction counts
as **wrong**.

## What these numbers cannot tell you

- One person, 48 forks: the ranges are wide. A small edge can go unseen. In `selftest.py`, a
  person who follows their intent half the time still leaves "knows it" against "blind" without a
  clear winner about 11 times in 100.
- "Clearly better" is not certain: a predictor with no skill at all still earns it up to about
  1 time in 20. Testing many predictors, or rerunning until one passes, makes that likely.
- Early points on the learning curve rest on very few forks and jump around.
- If you tend to click one position (say the first), a predictor can use that and beat blind
  guessing without knowing your intent. The scoreboard prints what "always the first option"
  would have scored so you can compare. A window that shuffles positions removes this.
- Results here are about these made-up screens, not about your own product.

## Checking the kit

```
python3 bench/check.py      # ends with ALL CHECKS PASS
python3 bench/selftest.py   # ends with SELFTEST PASSED
```

`selftest.py` invents three people (firm intent, noisy intent, picks at random) and two predictors
(one told the intent, one blind) and checks that the scoreboard tells them apart the right way
round and gives nobody a false edge on the random person.

To change the questions, edit `draw.py` or `build.py`, delete `forks/`, run `build.py`, then
`check.py`. Do not change them in the middle of a test.

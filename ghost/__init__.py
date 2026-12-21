"""Ghost Intel brain v2: calls the pick before the click, says why, learns from every click, knows when to ask.

Plain entry points:
  see.describe_options(htmls, state)        what each option looked like, in plain design words
  predict.predict(moment, project, state)   {pick, reason, sure}
  learn.learn(moment, prediction, click, project, state)
  gate.gate(moment, project, state)         act or ask, and how many options to show
  python -m ghost.scoreboard --state DIR    how it is doing
"""

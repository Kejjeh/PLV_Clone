# Lessons from past mistakes

When a review finds a mistake that could happen again, the fix PR adds a test for it. If a test can't catch it, the PR adds one line here instead. Keep this list short. Drop a line only when a test would catch the mistake anywhere it could happen again.

- The cloud build has less data than the owner's computer. The hourly job has no Statcast files, so it replaced a good nightly section with "unavailable". Ask what each build can read (#115).
- Days are not games. Calendar days taken from 162 games ended the season 24 days early. Every hitter was low together, so the ranking looked right. Compare a new total with an independent one (#109).
- A later step must not wipe out an earlier failure. The flag that holds back the publish was overwritten by the next step's success (#112).
- The data files run oldest to newest. "The first row for this name" is the retired player (#103).

# Clockbound Python Library

This a library to consume [ClockBound](https://github.com/aws/clock-bound) time error bounds in pure Python.
Instead of operating on timestamps directly, you can call `clockbound.now()` to get a `clockbound.TimeBound` object that represents the earliest and latest possible times according to ClockBound.
You can then use two `TimeBound` objects to deconflict events from eachother.

This allows you to implement interesting algorithms that do an end-run around several distributed systems problems, similar to how [Google uses TrueTime in Spanner](https://research.google/pubs/spanner-truetime-and-the-cap-theorem/).



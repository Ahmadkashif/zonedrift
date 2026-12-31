# zonedrift: what it must do

**For:** anyone who keeps meetings, bookings or alarms across countries, and anyone who runs a program that stores them as UTC times.

**Problem:** a meeting saved as a UTC time is right only while the clock rules it was saved with stay true. Countries change those rules, sometimes with days of notice.

## Acceptance criteria

1. Given a saved local time, a place and the day it was saved, it says whether the saved moment still matches the hour people meant. If not, it gives the size of the error, the right UTC time, the release of the time zone database that settled it, and what that release's notes say.
2. It handles hours that happen twice or never, says so, and does not judge dates outside 2014 to 2037. Its arithmetic matches a separate program.
3. It reads calendar files (.ics), with common repeat rules, and tables (.csv). Everything it can't read is listed with the reason.
4. `zonedrift check` and `zonedrift changes` work offline from the command line. `check` exits with 1 when something moved.
5. A replay of every release since 2015 shows how often meetings go wrong, how much notice there was, and how the tool compares with simpler checks. It gives the same result on every run.
6. `zonedrift demo` runs offline in under 60 seconds and writes one page that works without a network.

## Out of scope

- Changing the calendar. It reports, people fix.
- Predicting which country will change its clocks next.
- Events saved only as a UTC time, with no local time. The hour people meant is lost.

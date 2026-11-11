# Second annotation of MESSY DATETIMES: guidelines

Each string was published on a web page as the value of a date or time property. Write the moment the string denotes.

1. Answer in ISO 8601: `YYYY-MM-DDTHH:MM:SS` for a date and time, `YYYY-MM-DD` for a date without a time.
2. Keep a fraction of a second exactly as shown.
3. If the string shows a time zone, append it as an offset `+HH:MM` or `-HH:MM` (Z, UTC and GMT are `+00:00`; for a
   zone abbreviation, its offset on that date).
4. If the string does not give a complete calendar date (day, month and year), answer `NONE`.
5. Add nothing the string does not state: no time for a date alone, no zone where none is written.
6. Read the string alone. Do not use a parsing library or a language model. A dictionary or a calendar is fine for a
   month name or a script you do not read; if you cannot read a string, leave the answer empty and say so in the note.
7. Use the note for any doubt: a second possible reading, a string that looks broken.

Some strings are mangled by the template that printed them. The benchmark reads them by these conventions:

| Case | Convention | Example |
|---|---|---|
| the hour printed twice | read as written | `2024-11-1T04-04-00-00` is `2024-11-01T04:04:00+00:00` |
| a Z before an offset | drop the Z | `2024-10-24T10:00Z-5` is `2024-10-24T10:00:00-05:00` |
| a year then four digits | year, month, day | `2021-0420` is `2021-04-20` |
| a month name where the minutes belong | the date alone | `2024-11-23CET00:Nov` is `2024-11-23` |
| a zone on a string with no clock time | the date alone | `Thu, 19 Dec 2019GMT` is `2019-12-19` |
| a doubled sign before the offset | one minus | `2000-02-03T00:10:00--500` is `2000-02-03T00:10:00-05:00` |

Spaces at either end of a string are not part of it. `\n`, `\t` and `\r` inside a string are a line feed, a tab and
a carriage return as the page stored them.

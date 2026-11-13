# lubridate_worker.R: lubridate's parse_date_time as a column inferrer (messy_datetimes.inferrers), fed on stdin.
#
# A task is a line "TASK<tab>nk<tab>nh", then the k values and the held-out strings, one per line. The answer is a line
# "OK<tab>inference seconds<tab>parsing seconds<tab>the formats, best first (separated by \x1f)", then one line per
# held-out string: its ISO 8601 reading in UTC, or NA. "QUIT" ends the worker.
#
# The steps are parse_date_time's own (guess_formats with the orders, the formats ranked on a training set as its
# train = TRUE does, then the formats applied in that order, each to the strings the earlier ones left unread), with the
# training set drawn from the k values instead of from the strings it reads.
suppressMessages(library(lubridate))

# the documented broad orders set: eight date orders (numeric or named month, optional weekday) x seven time parts
# (H:M:S, H:M or none, with or without an offset, and the 12-hour clock): 56 orders
DATES <- c("Ymd", "dmY", "mdY", "dbY", "bdY", "Ybd", "adbY", "abdY")
TIMES <- c(" HMSz", " HMS", " HMz", " HM", "", " IMSp", " IMp")
ORDERS <- as.vector(outer(DATES, TIMES, paste0))
LOCALE <- Sys.getlocale("LC_TIME")

con <- file("stdin", open = "r", encoding = "UTF-8")
out <- stdout()
repeat {
  head <- readLines(con, n = 1)
  if (!length(head) || head == "QUIT") break
  f <- strsplit(head, "\t", fixed = TRUE)[[1]]
  k <- readLines(con, n = as.integer(f[2]), encoding = "UTF-8")
  held <- readLines(con, n = as.integer(f[3]), encoding = "UTF-8")
  t0 <- Sys.time()
  fmts <- lubridate:::.best_formats(lubridate:::.get_train_set(k), ORDERS, locale = LOCALE,
                                    lubridate:::.select_formats, drop = FALSE)
  t1 <- Sys.time()
  ans <- rep(NA_character_, length(held))
  if (length(fmts) && length(held)) {
    p <- parse_date_time(held, fmts, exact = TRUE, tz = "UTC", quiet = TRUE, locale = LOCALE)
    ok <- !is.na(p)
    ans[ok] <- format(p[ok], "%Y-%m-%dT%H:%M:%OS6+00:00")
  }
  t2 <- Sys.time()
  writeLines(paste0("OK\t", format(as.numeric(t1 - t0, units = "secs"), digits = 15), "\t",
                    format(as.numeric(t2 - t1, units = "secs"), digits = 15), "\t",
                    paste(fmts, collapse = "\x1f")), out)
  writeLines(ifelse(is.na(ans), "NA", ans), out)
  flush(out)
}

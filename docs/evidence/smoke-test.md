# End-to-end smoke test on the deployed site (T1)

**Type of evidence:** measured. `python tests/smoke_test.py https://lablend.duckdns.org` run from the admin laptop over the internet on 2026-12-19 20:25, deployed commit `f33d0f1`. The test signs in as the synthetic demo users and runs both key workflows, the access-control rules and every page. The password comes from the server's `.env` and is never printed.

The test books its slots relative to today, so it can be re-run on any day; the condition-photo count grows with every run because each run adds two versions.

```
PASS T2  /health reports app + database healthy
PASS T6  API without credentials is rejected (401)
PASS T1  student can log in
PASS T1  technician can log in
PASS T1  new student can register
PASS W1  search 'oscilloscope' finds items (3)
PASS W1  availability shows the existing 10:00-12:00 booking as a conflict
PASS W1  22 Dec 13:00-15:00 is available
PASS W1  booking a high-value item -> 'pending' (needs approval)
PASS W1  double booking the same slot is refused (409)
PASS W1  end before start is rejected (422)
PASS T6  student cannot use technician endpoints (403)
PASS W1  technician approves the pending booking
PASS T6  student cannot cancel another student's booking (404)
PASS W1  student joins the waitlist for the busy slot
PASS W2  booking #1 of a normal item is approved immediately
PASS W2  return #1 with condition photo succeeds
PASS W2  booking #2 of a normal item is approved immediately
PASS W2  return #2 with condition photo succeeds
PASS W2  returning the same booking twice is refused (409)
PASS W2  a fake 'image' is rejected by content check (415)
PASS W2  condition history has 16 versions (2 new)
PASS W2  presigned link downloads the latest photo
PASS TECH usage report exported to storage
PASS TECH report download link returns the CSV
PASS T6  read-only API token created
PASS T6  read token can read (/me)
PASS T6  read token cannot create bookings (403)
PASS T6  invalid token is rejected (401)
PASS UI  all 9 web pages render
PASS T6  student cannot open the technician dashboard (403)

31/31 checks passed
```

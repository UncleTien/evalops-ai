# T03 internal technical review

Internal review by a separate read-only agent. Not an external independent audit. No Critical defect was found.

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | Major, reproduced | A partial (budget-exhausted) candidate could PASS with a policy lacking coverage or error rules because required evidence did not check `completion` | Fixed. Required evidence needs `COMPLETE`. Tests in `test_t03_gates.py` and the API |
| 2 | Major, reasoned | A baseline case with no candidate result row was ignored | Fixed. It makes required evidence INCONCLUSIVE. Production always writes MISSING rows, so this was defense in depth |
| 3 | Minor, reproduced | Concurrent identical gate evaluations returned 409 for all but one | Fixed with an advisory lock. Test with 6 threads |
| 4 | Minor | `approved_by` on a release policy is self-declared | Documented limit. No release is possible with mock evidence |
| 5 | Minor | Replay broke after a software version bump and compared only the stored digest column | Fixed. Builder version excluded from the live comparison and reported separately. Replay also checks the stored report |
| 6 | Minor | Skipped packages in pip-audit still read as CLEAN. Operational differences are only informational | Skipped packages now fail as SCANNER_ERROR. Differences remain informational by design and are listed in the report |
| 7 | Minor | Typo candidate with an unknown scope gave INCONCLUSIVE. HTML evidence label hardcoded. No push trigger on main | Fixed: candidate validated first, label from the report, `main` added to push triggers |

No defect found in: approval path and DB guards, approval races, compatibility checks, decimal boundary arithmetic, precedence, CLI exit-code fail-closed behavior, HTML escaping, workflow permissions and triggers.

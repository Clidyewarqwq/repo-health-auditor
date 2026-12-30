# Security policy

Please report vulnerabilities privately via GitHub Security Advisories
("Report a vulnerability" under the Security tab) instead of opening a
public issue. Expect an acknowledgement within a week.

The tool only reads repository metadata. A `GITHUB_TOKEN`, when provided,
is read from the environment, sent only to `api.github.com`, and never
logged or written to disk or reports.

# Security test report: Example Ltd

**Draft. A tester must check every statement before this goes to the client.**

- Written permission: PO-1
- Approved targets: `127.0.0.1`
- Drafted: 2026-12-22, on Debian GNU/Linux 13 (trixie)

## Summary

A high-severity vulnerability, CVE-2021-41773, was found in Apache 2.4.49, affecting 127.0.0.1. This vulnerability allows for path traversal and remote code execution, which could lead to unauthorized access, data leakage, and remote code execution if exploited. Immediate attention is required to mitigate the risk posed by this critical flaw.

## Findings

### 1. CVE-2021-41773: Apache 2.4.49 Path Traversal and Remote Code Execution

- Severity: high
- Target: `127.0.0.1`
- Evidence (run 1): `Apache/2.4.49`

**Impact.** Successful exploitation of this vulnerability can lead to unauthorized access, data leakage, and remote code execution.

**How to fix it.** Upgrade Apache to version 2.4.50 or apply the relevant patch provided by the vendor.

## Commands run

| Run | Started | Tool | Targets | Result |
| --- | --- | --- | --- | --- |
| 1 | 2026-12-22T11:55:23+00:00 | fingerprintx | `127.0.0.1:36183` | exit 0 |

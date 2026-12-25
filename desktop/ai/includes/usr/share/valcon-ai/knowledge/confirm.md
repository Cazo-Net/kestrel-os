# Confirming a weakness
Keywords: confirm prove proof real false positive verify validate exploit injection sql xss scripting idor ssrf redirect traversal takeover impact evidence severity cvss
Only with permission, with the smallest test that proves it. Repeat it by hand, and save request, answer and time.
- SQL injection: compare the answers to `id=1 AND 1=1` and `id=1 AND 1=2`, or a delay. Then `sqlmap -r request.txt -p id --batch`. `--current-db` or `--tables` is proof enough. Don't dump customers' data.
- Cross-site scripting: show `alert(document.domain)` in your own session. dalfox helps.
- Access to others' data (IDOR): use two test accounts of your own, and read one record of the second one.
- SSRF: make the server call an address that you control, and show that request. Don't read internal secrets.
- Open redirect: show the full link and where it leads. Alone it is mostly low.
- File reading: one harmless file such as /etc/hostname.
- Outdated version: a version number alone is no proof. Debian and others repair without changing it. Look for the exact fix or a harmless check.
- Subdomain takeover: show the dangling DNS record and the provider's error page. Claim it only if the rules allow it.
A report needs: address, steps, request and answer, what an attacker gains, how to fix it.

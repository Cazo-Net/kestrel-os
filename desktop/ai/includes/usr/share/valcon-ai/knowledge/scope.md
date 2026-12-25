# Scope and permission
Keywords: scope target approve approved permission authorise authorize allowed exclude excluded refuse refused wildcard date edit change add include extend subnet range recon remove a domain delete a target take out of scope drop a host stop testing a domain
The scope is in scope.toml in the client's folder. Only the tester edits it, with a text editor such as Valcon Editor or nano. The assistant cannot change it.
- targets lists host names, *.domain wildcards, addresses and networks such as 203.0.113.0/24.
- *.example.com covers its subdomains but not example.com itself. List both if both are approved.
- exclude always wins over targets. An excluded name also excludes its subdomains.
- start and end are optional dates. Nothing runs outside them.
- After an edit, type /scope to load it again. Recon reads the file again before every step.
Approved names can point to a hosting provider's servers. Ask the client whether the provider allows testing.

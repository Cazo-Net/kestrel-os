# How to work through a test
Keywords: recon seal workspace report start begin engagement workflow step order plan method first next how test client scan discover validate
1. Get the client's written permission with exact targets and dates.
2. valcon-ai new NAME makes a folder for the client in ~/engagements and asks for the scope.
3. Discover: subfinder finds names, dnsx checks which resolve.
4. Scan: naabu finds open ports, fingerprintx names services, httpx names web servers, testssl checks encryption, katana crawls, ffuf guesses paths, nuclei checks for known weaknesses.
5. Validate by hand: confirm each weakness with the least intrusive test that proves it. sqlmap, msfconsole and zaproxy are for this and the tester runs them.
6. Record each confirmed finding with its evidence, then use /report for a draft.
In Recon, press "Report". "Add a finding of your own" is for what no scan reports. After the client's repairs, test again and tick "Fixed. I tested it again".
Where Valcon Recon is included, it (Meta+R) runs the scan in a window and makes a PDF report, and Client mode gives each client a sealed workspace.
A scanner result is a lead, not a finding. Check it for false positives first.

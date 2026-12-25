"""What CUPS says about the printers and what waits for them. Without Qt, because print-tell runs in the background."""
import re

from system import Failed

ASKED = ("job-id", "job-name", "job-state", "job-printer-uri", "job-printer-state-message")
SILENT = "It doesn't answer. Is it on, and in the same network?"
# What a printer reports, the worst first. It adds -error, -warning or -report, or nothing.
TROUBLES = (("media-empty|media-needed", "Out of paper."), ("media-jam", "Paper is stuck in it."), ("cover-open|door-open|interlock-open", "A cover is open."),
            ("input-tray-missing", "The paper tray is missing."), ("output-area-full|output-tray-missing", "The tray for printed pages is full or missing."),
            ("toner-empty|marker-supply-empty", "Out of ink or toner."), ("offline|connecting-to-device|timed-out|shutdown", SILENT),
            ("cups-missing-filter|cups-insecure-filter", "Its driver is missing or damaged. Remove the printer and add it again."),
            ("cups-pki-.*", "It does not prove who it is any more. If it was reset or replaced, remove it and add it again."),
            ("toner-low|marker-supply-low", "Ink or toner is running low."), ("media-low", "Paper is running low."))
MINOR = ("Ink or toner is running low.", "Paper is running low.")   # it goes on printing
REFUSED = "The last print failed, or was stopped at the printer."
STOPPED = 5


def trouble(state, message, reasons):
    """What keeps a printer from printing, in words for its owner, or nothing."""
    plain = [re.sub("-(error|warning|report)$", "", reason) for reason in ([reasons] if isinstance(reasons, str) else reasons)]
    for pattern, words in TROUBLES:
        if any(re.fullmatch(pattern, reason) for reason in plain):
            return words
    if re.search("may not exist|unavailable|not responding|unreachable|[Uu]nable to (connect|locate|resolve)|not connected", message):
        return SILENT
    return "Stopped after a fault." if state == STOPPED else ""


def look():
    """({printer: what CUPS knows about it}, [page of mine that waits], {printers that refused my last page})."""
    import cups
    try:
        server = cups.Connection()
        known = server.getPrinters()
        for name, here in known.items():
            here |= server.getPrinterAttributes(name, requested_attributes=["printer-is-temporary"])
        waiting = server.getJobs(my_jobs=True, requested_attributes=list(ASKED))
        done = server.getJobs("completed", my_jobs=True, limit=20, requested_attributes=list(ASKED))
    except (RuntimeError, cups.IPPError) as problem:
        raise Failed("The printing service does not answer.") from problem

    def printer(job):
        return job["job-printer-uri"].rpartition("/")[2]
    last = {}
    for number in sorted(done):
        last[printer(done[number])] = done[number]
    refused = {name for name, job in last.items() if job["job-state"] == cups.IPP_JOB_ABORTED or "canceled at printer" in job.get("job-printer-state-message", "")}
    return known, [(number, job.get("job-name") or "Untitled", printer(job), job["job-state"] == cups.IPP_JOB_PROCESSING)
                   for number, job in sorted(waiting.items())], refused

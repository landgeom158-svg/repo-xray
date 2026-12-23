# Security

Repo X-Ray runs entirely on your own machine:

- It only **reads** the folder you point it at; it never modifies scanned files.
- It makes **no network requests** and collects no telemetry.
- It does not follow symlinks, skips binary files, and caps file size and
  file count so a huge or hostile folder cannot hang the scan.
- All scanned text is HTML-escaped before it goes into the generated report.

If you find a security issue, please open a GitHub issue describing it
(without including private code or personal data) so it can be fixed.

#!/usr/bin/env python3
#API KEYS https://archive.org/account/s3.php
import argparse, json, os, sys, time, urllib.error, urllib.parse, urllib.request

UA = "Mozilla/5.0 (compatible; link-archiver/1.0)"
# --- HIER DEINE KEYS EINTRAGEN (von https://archive.org/account/s3.php) ---
# Leer lassen ("") = Keys aus Umgebungsvariablen nutzen bzw. anonymer Modus.
IA_ACCESS_KEY = "W19DGY1kGtEwPvlu"
IA_SECRET_KEY = "nnb5fBY2rtWxcbak"
# -----------------------------------------------------------------------
ACCESS = IA_ACCESS_KEY or os.getenv("IA_ACCESS_KEY")
SECRET = IA_SECRET_KEY or os.getenv("IA_SECRET_KEY")


def read_urls(path):
    seen, urls = set(), []
    with open(path, encoding="utf-8") as f:
        for line in f:
            u = line.strip()
            if not u or u.startswith("#"):
                continue
            if not u.lower().startswith(("http://", "https://")):
                print(f"  Uebersprungen (keine URL): {u}")
                continue
            if u not in seen:
                seen.add(u)
                urls.append(u)
    return urls


def load_done(path):
    done = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 3 and parts[0] == "OK":
                    done[parts[1]] = parts[2]
    return done


def save_simple(url, timeout):
    """Anonymer Weg: GET auf /save/<url>."""
    quoted = urllib.parse.quote(url, safe=":/?&=%#@+,;~!$'()*[]")
    req = urllib.request.Request("https://web.archive.org/save/" + quoted,
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        loc = r.headers.get("Content-Location")
        if loc:
            return "https://web.archive.org" + loc
        if "/web/" in r.geturl():
            return r.geturl()
        raise RuntimeError("Kein Snapshot in der Antwort gefunden")


def _api(endpoint, data, timeout):
    headers = {"User-Agent": UA, "Accept": "application/json",
               "Authorization": f"LOW {ACCESS}:{SECRET}"}
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request("https://web.archive.org" + endpoint,
                                 data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def save_api(url, timeout):
    """Authentifizierter Weg (SPN2) mit Status-Abfrage."""
    job = _api("/save", {"url": url, "capture_all": "1"}, timeout)
    job_id = job.get("job_id")
    if not job_id:
        raise RuntimeError(job.get("message", "Kein job_id erhalten"))
    for _ in range(60):
        time.sleep(5)
        st = _api(f"/save/status/{job_id}", None, timeout)
        if st.get("status") == "success":
            return f"https://web.archive.org/web/{st['timestamp']}/{st['original_url']}"
        if st.get("status") == "error":
            raise RuntimeError(st.get("message", "Fehler beim Archivieren"))
    raise RuntimeError("Zeitueberschreitung beim Warten auf den Job")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="Textdatei mit einer URL pro Zeile")
    ap.add_argument("--results", default="archive_results.tsv",
                    help="Ergebnisdatei (Standard: archive_results.tsv)")
    ap.add_argument("--delay", type=float, default=15,
                    help="Pause zwischen Anfragen in Sekunden (Standard: 15)")
    ap.add_argument("--retries", type=int, default=3, help="Versuche pro URL (Standard: 3)")
    ap.add_argument("--timeout", type=int, default=120, help="Timeout je Anfrage in Sekunden")
    args = ap.parse_args()

    urls = read_urls(args.input)
    done = load_done(args.results)
    save = save_api if (ACCESS and SECRET) else save_simple
    print(f"{len(urls)} URLs, Modus: {'API (authentifiziert)' if save is save_api else 'anonym'}")

    ok = fail = 0
    with open(args.results, "a", encoding="utf-8") as out:
        for i, url in enumerate(urls, 1):
            if url in done:
                print(f"[{i}/{len(urls)}] bereits archiviert: {url}")
                ok += 1
                continue
            print(f"[{i}/{len(urls)}] {url}")
            snapshot, err = None, None
            for attempt in range(1, args.retries + 1):
                try:
                    snapshot = save(url, args.timeout)
                    break
                except urllib.error.HTTPError as e:
                    err = f"HTTP {e.code}"
                    wait = 60 * attempt if e.code in (429, 503) else 10 * attempt
                except Exception as e:
                    err = str(e)
                    wait = 10 * attempt
                print(f"   Versuch {attempt}/{args.retries} fehlgeschlagen ({err}), warte {wait:.0f}s")
                if attempt < args.retries:
                    time.sleep(wait)
            if snapshot:
                print(f"   OK -> {snapshot}")
                out.write(f"OK\t{url}\t{snapshot}\n")
                ok += 1
            else:
                print(f"   FEHLER: {err}")
                out.write(f"FEHLER\t{url}\t{err}\n")
                fail += 1
            out.flush()
            if i < len(urls):
                time.sleep(args.delay)

    print(f"\nFertig: {ok} erfolgreich, {fail} fehlgeschlagen. Ergebnisse in {args.results}")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nAbgebrochen. Bei erneutem Start wird dort weitergemacht.")
        sys.exit(130)

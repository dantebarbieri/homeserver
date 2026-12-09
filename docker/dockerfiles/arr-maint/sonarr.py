"""Sonarr rules. See docker/docs/SONARR.md ("Queue maintenance").

Sonarr lists one queue row per episode; the engine groups them by download.
  - importPending/importBlocked/importFailed:
      * every file importable (Sonarr reports no rejections) and mapped to the queued series,
        together covering exactly the queued episodes, e.g. "matched to series by ID.
        Automatic import is not possible" -> ManualImport as Sonarr mapped them (copy for
        torrents to keep hardlinks, move for usenet)
      * one file whose only rejections are episode-numbering parse failures (anime absolute
        numbers read as SxxEyy, "Invalid season or episode", "not found in the grabbed
        release") and a download grabbed for exactly one episode -> ManualImport into that
        episode (copy for torrents to keep hardlinks, move for usenet)
      * a one-season pack whose files are all rejected only for numbering (anime "S4 - 01" read
        as 1x01) and whose files' episode numbers are exactly the queued ones -> ManualImport
        each file into the same-numbered episode of the grabbed season
      * same release as the existing file, or every file rejected as "not an upgrade"
        -> blocklist + remove (Sonarr re-searches)
      * quality, language or custom-format rejections are never overridden
"""
import os, re, urllib.parse, urllib.error
from arr_maint import Arr, DRY, NOT_UPGRADE, norm, stem

# Rejections that only mean Sonarr couldn't map the file name to the grabbed episode.
NUMBERING = re.compile(r"not found in the grabbed release|invalid season or episode|unable to (parse|identify)"
                       r"|episode.*(was not|wasn't|not) (found|parsed)|manual import required", re.I)
# Sonarr's sample check needs the runtime from ffprobe; this is what it reports when the file can't be read.
UNREADABLE = re.compile(r"unable to determine if file is a sample", re.I)


class App(Arr):
    name = "Sonarr"
    url = "http://sonarr:8989"
    media_id = "seriesId"
    media = "series"
    queue_params = "includeSeries=true&includeEpisode=true&includeUnknownSeriesItems=true"
    category_field = "tvCategory"
    missing_command = {"name": "MissingEpisodeSearch", "monitored": True}
    missing_hours = 168.0
    tag = "tv"

    def label(self, rows):
        r = rows[0]
        eps = sorted((e.get("seasonNumber", 0), e.get("episodeNumber", 0)) for e in (x.get("episode") for x in rows) if e)
        tag = (f" S{eps[0][0]:02d}E{eps[0][1]:02d}" + (f" (+{len(eps) - 1})" if len(eps) > 1 else "")) if eps else ""
        return f"{(r.get('series') or {}).get('title', '?')}{tag}"

    def episode_file(self, eid):
        return self.api(f"/episode/{eid}").get("episodeFileId") or 0

    def same_as_existing(self, cand, eids):
        """True if the downloaded file is the release already in the library for those episodes."""
        for eid in eids:
            fid = self.episode_file(eid)
            if fid:
                ef = self.api(f"/episodefile/{fid}")
                if cand.get("size") == ef.get("size") or stem(cand.get("path")) in {norm(ef.get("sceneName"))} - {""}:
                    return True
        return False

    def fix_import(self, rows, torrent):
        r = rows[0]
        eids = sorted({x["episodeId"] for x in rows if x.get("episodeId")})
        try:
            cands = self.api("/manualimport?" + urllib.parse.urlencode({"downloadId": r["downloadId"], "filterExistingFiles": "true"}))
        except urllib.error.HTTPError as e:
            return None, f"Sonarr could not list the download's files (HTTP {e.code})"
        unreadable = [c for c in cands or [] if any(UNREADABLE.search(x["reason"]) for x in c.get("rejections", []))]
        cands = [c for c in cands or [] if not any(re.search(r"sample", x["reason"], re.I) for x in c.get("rejections", []))]
        if not cands:
            if unreadable:
                # Usually a corrupt download (missing usenet articles); left to the user in case ffprobe itself broke.
                return None, "Sonarr can't read the file's media info (likely corrupt); blocklist the release if so"
            return None, "no importable files found in the download"
        other = {(c.get("series") or {}).get("id") for c in cands} - {None, r["seriesId"]}
        if other:
            return None, f"files match a different series (id {sorted(other)})"
        if len(cands) == 1 and self.same_as_existing(cands[0], eids):
            self.remove(rows)
            return "same release as the existing file -> blocklisted", None
        reasons = [x["reason"] for c in cands for x in c.get("rejections", [])]
        if reasons and all(NOT_UPGRADE.search(x) for x in reasons) and all(c.get("rejections") for c in cands):
            self.remove(rows)
            return "not an upgrade -> blocklisted", None
        mapped = [e["id"] for c in cands for e in c.get("episodes") or []]
        if (eids and not reasons and all((c.get("series") or {}).get("id") == r["seriesId"] for c in cands)
                and len(mapped) == len(set(mapped)) and set(mapped) == set(eids)):
            first = os.path.basename(cands[0]["path"]) + (f" (+{len(cands) - 1} files)" if len(cands) > 1 else "")
            if DRY:
                return f"DRY would import {first} ({'copy' if torrent else 'move'})", None
            before = {eid: self.episode_file(eid) for eid in eids}
            cid = self.api("/command", "POST", {"name": "ManualImport", "importMode": "copy" if torrent else "move", "files": [{
                "path": c["path"], "folderName": c.get("folderName", ""), "seriesId": r["seriesId"],
                "episodeIds": [e["id"] for e in c["episodes"]], "quality": c["quality"], "languages": c.get("languages", []),
                "releaseGroup": c.get("releaseGroup"), "indexerFlags": c.get("indexerFlags", 0),
                "releaseType": c.get("releaseType") or ("singleEpisode" if len(c["episodes"]) == 1 else "multiEpisode"),
                "downloadId": r["downloadId"]} for c in cands]})["id"]
            self.wait(cid)
            if all(self.episode_file(eid) not in (0, before[eid]) for eid in eids):
                return f"imported {first}", None
            return None, "manual import ran but the episode files did not change"
        c = cands[0]
        rej = [x["reason"] for x in c.get("rejections", [])]
        if len(cands) == 1 and len(eids) == 1 and rej and all(NUMBERING.search(x) for x in rej):
            if DRY:
                return f"DRY would import {os.path.basename(c['path'])} as episode {eids[0]} ({'copy' if torrent else 'move'})", None
            before = self.episode_file(eids[0])
            # Sonarr couldn't parse the episode from the name, so quality and languages come from the grab.
            cid = self.api("/command", "POST", {"name": "ManualImport", "importMode": "copy" if torrent else "move", "files": [{
                "path": c["path"], "folderName": c.get("folderName", ""), "seriesId": r["seriesId"], "episodeIds": eids,
                "quality": r.get("quality") or c.get("quality"), "languages": r.get("languages") or c.get("languages", []),
                "releaseGroup": c.get("releaseGroup"), "indexerFlags": c.get("indexerFlags", 0),
                "releaseType": "singleEpisode", "downloadId": r["downloadId"]}]})["id"]
            self.wait(cid)
            after = self.episode_file(eids[0])
            if after and after != before:
                return f"imported {os.path.basename(c['path'])} (episode numbering mismatch)", None
            return None, "manual import ran but the episode file did not change"
        pack = self.season_pack(rows, cands)
        if pack:
            if DRY:
                return f"DRY would import {len(pack)} files into season {rows[0]['episode']['seasonNumber']} ({'copy' if torrent else 'move'})", None
            before = {eid: self.episode_file(eid) for eid in eids}
            cid = self.api("/command", "POST", {"name": "ManualImport", "importMode": "copy" if torrent else "move", "files": [{
                "path": c["path"], "folderName": c.get("folderName", ""), "seriesId": r["seriesId"], "episodeIds": [eid],
                "quality": r.get("quality") or c.get("quality"), "languages": r.get("languages") or c.get("languages", []),
                "releaseGroup": c.get("releaseGroup"), "indexerFlags": c.get("indexerFlags", 0),
                "releaseType": "singleEpisode", "downloadId": r["downloadId"]} for c, eid in pack]})["id"]
            self.wait(cid)
            if all(self.episode_file(eid) not in (0, before[eid]) for eid in eids):
                return f"imported {len(pack)} files into season {rows[0]['episode']['seasonNumber']} (episode numbering mismatch)", None
            return None, "manual import ran but the episode files did not change"
        return None, "; ".join(dict.fromkeys(reasons))[:200] or "stuck with no rejections"

    @staticmethod
    def season_pack(rows, cands):
        """[(file, episode id)] for a one-season pack Sonarr numbered in the wrong season, else None.

        Anime packs named "Show S4 - 01" parse as absolute 1 -> 1x01 and are rejected as "not
        found in the grabbed release". When the grab covers one season, every file is rejected
        only for numbering, maps to one episode of the queued series, and the files' episode
        numbers are exactly the queued episode numbers (each once), the file numbered N belongs
        to episode N of the grabbed season.
        """
        eps = [x.get("episode") for x in rows]
        if not all(eps) or len({e["seasonNumber"] for e in eps}) != 1:
            return None
        queued = {e["episodeNumber"]: x["episodeId"] for e, x in zip(eps, rows)}
        if len(queued) != len(rows) or len(cands) != len(queued):
            return None
        pack = []
        for c in cands:
            rej = [x["reason"] for x in c.get("rejections", [])]
            got = c.get("episodes") or []
            if (not rej or not all(NUMBERING.search(x) for x in rej) or len(got) != 1
                    or (c.get("series") or {}).get("id") != rows[0]["seriesId"]):
                return None
            pack.append((c, queued.get(got[0].get("episodeNumber"))))
        if None in (eid for _, eid in pack) or len({eid for _, eid in pack}) != len(pack):
            return None
        return pack

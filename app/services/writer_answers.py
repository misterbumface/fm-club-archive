"""Small writer replies with an explicit, session-local route to the original evidence."""

import json

LOOKUP_LIMIT = 4
LIMIT = 500
GUIDE = (
    "Archive replies are previews when marked. For full evidence call read with the "
    "returned detail_document as document. Use next_offset on the original question for more rows. "
    "A page is not a total. Use only the lookups needed."
)
FIELDS = {
    "performances": "id name side rating goals assists",
    "chances": "minute team player ended distance_m xg",
    "statistics": "team possession shots shots_on_target expected_goals clear_cut_chances",
    "squad": "id name role games rating goals assists",
    "competitions": "competition name scope",
    "tactics": "fixture date result",
    "table": "position name played points difference",
    "results": "match result competition",
    "schedule": "fixture date home away competition",
}


def encode(value):
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


class WriterAnswers:
    def __init__(self):
        self.documents = {}

    def ask(self, name, args, fetch):
        document = args.get("document")
        if name == "read" and isinstance(document, str) and document.startswith("detail:"):
            if args.get("offset"):
                return {"error": "A detail document covers one page. Pass offset to the original question."}
            return self.documents.get(document, {"error": "Unknown detail document in this session."})
        return self.preview(fetch(), args.get("section") or name, args.get("offset", 0))

    def preview(self, result, section, offset=0):
        if len(encode(result)) <= LIMIT:
            return result
        token = f"detail:{len(self.documents) + 1}"
        meta = {"preview": True, "detail_document": token}
        if isinstance(result, dict):
            for key in ("as_of", "source", "subject", "next_offset"):
                if key in result:
                    meta[key] = result[key]
        rows = result.get("data", result) if isinstance(result, dict) else result
        self.documents[token] = result
        if isinstance(rows, list):
            # Paginate at the first omitted row, including indexes normally returned whole.
            selected = []
            fields = FIELDS.get(section, "").split()
            if fields and all(isinstance(item, dict) and set(fields) <= item.keys() for item in rows):
                meta["columns"] = fields
            for item in rows:
                row = [item[k] for k in fields] if "columns" in meta else item
                candidate = dict(meta, data=selected + [row])
                if len(selected) + 1 < len(rows):
                    candidate["next_offset"] = offset + len(selected) + 1
                if len(encode(candidate)) > LIMIT:
                    break
                selected.append(row)
                answer = candidate
            if selected:
                return answer
            meta.pop("columns", None)
        # Keep complete values, never a clipped quotation or partial number.
        if isinstance(rows, dict):
            values = {}
            for k, v in rows.items():
                if k not in meta and len(encode(dict(meta, data={**values, k: v}))) <= LIMIT:
                    values[k] = v
                elif isinstance(v, list) and k not in meta:
                    # Include whole rows from nested tables, never detach SQL rows from their headings.
                    if k == "rows" and values.get("columns") != rows.get("columns"):
                        continue
                    part = []
                    for item in v:
                        if len(encode(dict(meta, data={**values, k: part + [item]}))) > LIMIT:
                            break
                        part.append(item)
                    if part:
                        values[k] = part
            if values:
                return dict(meta, data=values)
        return meta

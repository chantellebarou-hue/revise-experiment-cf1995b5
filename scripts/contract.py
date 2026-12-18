"""Inspect case contracts and check the recognizable structural subset. No automatic filling."""
import argparse
import hashlib
import json
import math
import re
import sys
from audit import review_result
from pathlib import Path


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key: " + k)
        result[k] = v
    return result


def finite(s):
    x = float(s)
    if not math.isfinite(x):
        raise ValueError("non-finite JSON number: " + s)
    return x


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                      parse_float=finite, parse_constant=finite)


def extract(contract):
    """Resolve simple lists, field descriptions or a JSON Schema. Retain uncertain forms."""
    notes = []
    if isinstance(contract, dict):
        if "properties" in contract and isinstance(contract["properties"], dict):
            return contract, notes
        for wrapper in ("result.json", "result_json", "schema", "json_schema"):
            if wrapper in contract and isinstance(contract[wrapper], (dict, list)):
                spec, sub = extract(contract[wrapper])
                return spec, sub + ["inspect wrapper siblings manually: " + wrapper]
        names = []
        for k in ("fields", "required_fields", "required_keys", "required_output_fields",
                  "required", "output_fields", "top_level_keys"):
            if isinstance(contract.get(k), (dict, list)):
                names.extend(list(contract[k]))
        if names:
            notes.append("field list inferred; check types, nesting and surrounding text manually")
            contract = names
        else:
            notes.append("tentative direct field map; verify descriptions and any metadata")
            return {"properties": contract}, notes
    keys = {}
    if isinstance(contract, list):
        for x in contract:
            name = x if isinstance(x, str) else next((x.get(k) for k in ("key", "field", "name")
                                                      if isinstance(x.get(k), str)), None) if isinstance(x, dict) else None
            if isinstance(name, str) and re.fullmatch(r"[\w-]+", name):
                keys[name] = x if isinstance(x, dict) else {}
            else:
                notes.append("unparsed field entry: " + str(x)[:180])
    if not keys:
        notes.append("no reliable key extraction; transcribe the contract manually")
    return {"properties": keys}, notes


def matches(obj, typ):
    return {"object": isinstance(obj, dict), "array": isinstance(obj, list),
            "integer": type(obj) is int, "number": type(obj) in (float, int),
            "string": isinstance(obj, str), "boolean": type(obj) is bool,
            "null": obj is None}.get(typ, True)


def validate(case, result):
    schema, notes = extract(case.get("output_contract"))
    errors = []
    if not isinstance(result, dict):
        return ["result.json must be an object"], notes
    if "case_id" not in case or case["case_id"] is None:
        notes.append("case_id absent in source; inspect task and report gap")
    if "case_id" not in result or type(result["case_id"]) is not type(case.get("case_id")) or \
            result["case_id"] != case.get("case_id"):
        errors.append("case_id absent or changed")

    def walk(value, spec, path):
        if value is None or value == [] or value == {} or (isinstance(value, str) and not value.strip()):
            notes.append("check empty/unknown with reason at " + path)
        if not isinstance(spec, dict):
            return
        typ = spec.get("type")
        if isinstance(typ, str):
            typ = [typ]
        if isinstance(typ, list) and not any(matches(value, t) for t in typ if isinstance(t, str)):
            errors.append(f"{path}: expected {typ}")
        if isinstance(spec.get("enum"), list) and value not in spec["enum"]:
            errors.append(path + ": outside enum")
        if "const" in spec and value != spec["const"]:
            errors.append(path + ": differs from const")
        if type(value) in (int, float):
            for k, v in (("minimum", 1), ("maximum", -1)):
                if type(spec.get(k)) in (int, float) and v * value < v * spec[k]:
                    errors.append(path + ": violates " + k)
        if isinstance(value, dict):
            props = spec.get("properties", {})
            if not isinstance(props, dict):
                props = {}
            req = spec.get("required", [])
            needed = {k for k in req if isinstance(k, str)} if isinstance(req, list) else set()
            if path == "$" and props.keys() - needed:
                notes.append("Platform completeness checks every top-level contract field, including schema-optional ones.")
                needed.update(props)
            errors.extend(path + ": missing " + k for k in sorted(needed - value.keys()))
            if spec.get("additionalProperties") is False:
                errors.extend(path + ": unexpected " + k for k in sorted(value.keys() - props.keys()))
            for k, v in value.items():
                walk(v, props.get(k), path + "." + k)
        if isinstance(value, list):
            if type(spec.get("minItems")) is int and len(value) < spec["minItems"]:
                errors.append(path + ": too few entries")
            if type(spec.get("maxItems")) is int and len(value) > spec["maxItems"]:
                errors.append(path + ": too many entries")
            for i, v in enumerate(value):
                walk(v, spec.get("items"), f"{path}[{i}]")

    walk(result, schema, "$")
    issues, review = review_result(case, result)
    errors.extend(issues)
    notes.extend(review)
    return errors, notes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", type=Path)
    p.add_argument("result", nargs="?", type=Path)
    args = p.parse_args()
    case = load(args.case)
    raw = case.get("output_contract")
    schema, notes = extract(raw)
    summary = dict(case_id=case.get("case_id"), sha256=hashlib.sha256(args.case.read_bytes()).hexdigest(),
                   input_keys=list(case), inferred_fields=list(schema["properties"]),
                   manual_review=notes, scope="contract subset + common version, locator and cost checks; inspect raw input")
    if args.result is None:
        summary["output_contract"] = raw
    else:
        errors, notes = validate(case, load(args.result))
        summary.update(errors=errors, manual_review=notes[:40], review_count=len(notes))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int(bool(summary.get("errors")))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, TypeError, AttributeError) as e:
        sys.exit(f"input or schema error: {e}")

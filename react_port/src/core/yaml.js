// yaml.js — the YAML subset the app actually exchanges with disk.
//
// `assumptions/serialize.py` writes/reads YAML via `yaml.safe_dump`, which for
// these models always produces block style: 2-space indents, `- ` sequences at
// the parent key's indent, single-quoted strings only where a bare scalar would
// be ambiguous (`'2015-01-01'`, `'0'`), and `[]` / `{}` for empty collections.
// This module implements exactly that subset so the browser can load the repo's
// real `presets/*.yaml` and `assumptions.yaml` files — `test/yaml.mjs` proves it
// by re-parsing a real preset and comparing it to the dumped JSON.

const NUMBER = /^-?\d+$/;
const FLOAT = /^-?\d*\.\d+(e[-+]?\d+)?$/i;

function parseScalar(text) {
  const value = text.trim();
  if (value === "" ) return null;
  if (value === "[]") return [];
  if (value === "{}") return {};
  if (value === "~" || value === "null" || value === "Null" || value === "NULL") return null;
  if (value === "true" || value === "True") return true;
  if (value === "false" || value === "False") return false;
  if (value.startsWith("'") && value.endsWith("'") && value.length >= 2) return value.slice(1, -1).replace(/''/g, "'");
  if (value.startsWith('"') && value.endsWith('"') && value.length >= 2) {
    try {
      return JSON.parse(value);
    } catch {
      return value.slice(1, -1);
    }
  }
  if (value.startsWith("[") && value.endsWith("]")) {
    const inner = value.slice(1, -1).trim();
    if (!inner) return [];
    return splitFlow(inner).map(parseScalar);
  }
  if (value.startsWith("{") && value.endsWith("}")) {
    const inner = value.slice(1, -1).trim();
    const out = {};
    if (!inner) return out;
    for (const pair of splitFlow(inner)) {
      const split = pair.indexOf(":");
      if (split < 0) continue;
      out[String(parseScalar(pair.slice(0, split)))] = parseScalar(pair.slice(split + 1));
    }
    return out;
  }
  if (NUMBER.test(value)) return Number(value);
  if (FLOAT.test(value)) return Number(value);
  return value;
}

/** Split a flow collection on commas that are not inside quotes or brackets. */
function splitFlow(text) {
  const parts = [];
  let depth = 0;
  let quote = null;
  let current = "";
  for (const character of text) {
    if (quote) {
      current += character;
      if (character === quote) quote = null;
      continue;
    }
    if (character === "'" || character === '"') {
      quote = character;
      current += character;
      continue;
    }
    if (character === "[" || character === "{") depth += 1;
    if (character === "]" || character === "}") depth -= 1;
    if (character === "," && depth === 0) {
      parts.push(current);
      current = "";
      continue;
    }
    current += character;
  }
  if (current.trim()) parts.push(current);
  return parts;
}

/** Strip comments and blank lines, keeping indentation. */
function significantLines(text) {
  const lines = [];
  for (const raw of String(text).split(/\r?\n/)) {
    if (!raw.trim()) continue;
    if (/^\s*#/.test(raw)) continue;
    if (raw.trim() === "---") continue;
    // An unquoted ` #` starts a comment in block style.
    let comment = -1;
    let quote = null;
    for (let index = 0; index < raw.length; index += 1) {
      const character = raw[index];
      if (quote) {
        if (character === quote) quote = null;
        continue;
      }
      if (character === "'" || character === '"') quote = character;
      else if (character === "#" && (index === 0 || /\s/.test(raw[index - 1]))) {
        comment = index;
        break;
      }
    }
    const line = (comment >= 0 ? raw.slice(0, comment) : raw).replace(/\s+$/, "");
    if (!line.trim()) continue;
    lines.push({ indent: line.match(/^ */)[0].length, text: line.trim() });
  }
  return lines;
}

/** Parse a block-style YAML document into plain JS values. */
export function fromYaml(text) {
  const lines = significantLines(text);
  if (!lines.length) return {};
  let index = 0;

  const parseBlock = (indent) => {
    if (index >= lines.length) return null;
    if (lines[index].text.startsWith("- ")) return parseSequence(indent);
    if (lines[index].text === "-") return parseSequence(indent);
    return parseMapping(indent);
  };

  const parseSequence = (indent) => {
    const out = [];
    while (index < lines.length && lines[index].indent === indent && lines[index].text.startsWith("-")) {
      const line = lines[index];
      const rest = line.text.slice(1).trim();
      if (!rest) {
        index += 1;
        out.push(index < lines.length && lines[index].indent > indent ? parseBlock(lines[index].indent) : null);
        continue;
      }
      if (rest.includes(":") && !/^['"]/.test(rest) && !rest.startsWith("[") && !rest.startsWith("{")) {
        // Inline first key of a mapping item: re-read the item as a mapping whose
        // first line is this one (plus any deeper lines at indent + 2).
        lines[index] = { indent: indent + 2, text: rest };
        out.push(parseMapping(indent + 2));
        continue;
      }
      index += 1;
      out.push(parseScalar(rest));
    }
    return out;
  };

  const parseMapping = (indent) => {
    const out = {};
    while (index < lines.length && lines[index].indent === indent && !lines[index].text.startsWith("- ")) {
      const line = lines[index];
      const split = findKeySeparator(line.text);
      if (split < 0) {
        index += 1;
        continue;
      }
      const key = String(parseScalar(line.text.slice(0, split)));
      const value = line.text.slice(split + 1).trim();
      index += 1;
      if (value) {
        out[key] = parseScalar(value);
        continue;
      }
      if (index < lines.length && lines[index].indent > indent) {
        out[key] = parseBlock(lines[index].indent);
      } else if (index < lines.length && lines[index].indent === indent && lines[index].text.startsWith("- ")) {
        out[key] = parseSequence(indent);
      } else {
        out[key] = null;
      }
    }
    return out;
  };

  return parseBlock(lines[0].indent);
}

/** Position of the `:` that separates a key from its value. */
function findKeySeparator(text) {
  let quote = null;
  for (let index = 0; index < text.length; index += 1) {
    const character = text[index];
    if (quote) {
      if (character === quote) quote = null;
      continue;
    }
    if (character === "'" || character === '"') {
      quote = character;
      continue;
    }
    if (character === ":" && (index === text.length - 1 || /\s/.test(text[index + 1]))) return index;
  }
  return -1;
}

// ------------------------------------------------------------------ emitting

function needsQuote(value) {
  if (value === "") return true;
  if (/^[-?:,\[\]{}#&*!|>'"%@`]/.test(value)) return true;
  if (/[:#]\s/.test(value)) return true;
  if (/^\s|\s$/.test(value)) return true;
  if (/^(true|false|null|~|yes|no)$/i.test(value)) return true;
  if (NUMBER.test(value) || FLOAT.test(value)) return true; // e.g. a map key '0'
  return false;
}

function emitScalar(value) {
  if (value === null || value === undefined) return "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") return Number.isFinite(value) ? String(value) : "null";
  const text = String(value);
  return needsQuote(text) ? `'${text.replace(/'/g, "''")}'` : text;
}

/** Serialise plain JS values as block-style YAML (`yaml.safe_dump` shape). */
export function toYaml(value, indent = 0) {
  const pad = " ".repeat(indent);
  if (Array.isArray(value)) {
    if (!value.length) return "[]";
    return value
      .map((item) => {
        if (item !== null && typeof item === "object") {
          const body = toYaml(item, indent + 2);
          return `${pad}- ${body.trimStart()}`;
        }
        return `${pad}- ${emitScalar(item)}`;
      })
      .join("\n");
  }
  if (value !== null && typeof value === "object") {
    const entries = Object.entries(value);
    if (!entries.length) return "{}";
    return entries
      .map(([key, item]) => {
        const label = needsQuote(key) ? `'${key.replace(/'/g, "''")}'` : key;
        if (item !== null && typeof item === "object") {
          const keys = Array.isArray(item) ? item.length : Object.keys(item).length;
          if (!keys) return `${pad}${label}: ${Array.isArray(item) ? "[]" : "{}"}`;
          if (Array.isArray(item)) return `${pad}${label}:\n${toYaml(item, indent)}`;
          return `${pad}${label}:\n${toYaml(item, indent + 2)}`;
        }
        return `${pad}${label}: ${emitScalar(item)}`;
      })
      .join("\n");
  }
  return `${pad}${emitScalar(value)}`;
}

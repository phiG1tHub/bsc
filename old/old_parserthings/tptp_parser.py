"""Simple TPTP parser for `fof` and `cnf` statements.

Provides `parse_tptp(text)` which returns a list of dicts with keys:
 - `type`: 'fof' or 'cnf'
 - `name`: formula name (string)
 - `role`: role (string)
 - `formula`: raw formula string

This is intentionally lightweight (no full logical parsing) but correctly
extracts top-level arguments even when the formula contains nested
parentheses or commas.
"""

import os
import re
from typing import List, Dict

from old.old_parserthings import fof_parser


def _strip_comments(text: str) -> str:
   # Remove lines starting with % or # (common TPTP and other comments)
   lines = []
   for ln in text.splitlines():
      stripped = ln.lstrip()
      if stripped.startswith('%') or stripped.startswith('#'):
         continue
      # remove inline % comments
      if '%' in ln:
         ln = ln.split('%', 1)[0]
      lines.append(ln)
   return '\n'.join(lines)


def _find_statements(text: str) -> List[Dict[str, str]]:
   results = []
   # find occurrences of fof or cnf followed by '('
   for m in re.finditer(r"\b(fof|cnf)\s*\(", text, flags=re.IGNORECASE):
      typ = m.group(1).lower()
      start = m.end()  # position after '('
      # scan until the matching closing parenthesis
      depth = 1
      i = start
      while i < len(text) and depth > 0:
         ch = text[i]
         if ch == '(':
            depth += 1
         elif ch == ')':
            depth -= 1
         i += 1
      if depth != 0:
         # unmatched parentheses; skip this occurrence
         continue
      content = text[start:i-1].strip()  # inside the outer parentheses
      # after the closing ) there may be whitespace then a period
      # find the trailing period (.) if present
      j = i
      while j < len(text) and text[j].isspace():
         j += 1
      if j < len(text) and text[j] == '.':
         endpos = j+1
      else:
         endpos = i

      # split content by top-level commas into three parts
      parts = _split_top_level_commas(content)
      if len(parts) >= 3:
         name = parts[0].strip()
         role = parts[1].strip()
         formula = ','.join(parts[2:]).strip()
         results.append({'type': typ, 'name': name, 'role': role, 'formula': formula, 'span': (m.start(), endpos)})
   return results


def _split_top_level_commas(s: str) -> List[str]:
   parts = []
   buf = []
   depth = 0
   i = 0
   in_single = False
   in_double = False
   while i < len(s):
      ch = s[i]
      if ch == "'" and not in_double:
         in_single = not in_single
         buf.append(ch)
      elif ch == '"' and not in_single:
         in_double = not in_double
         buf.append(ch)
      elif not in_single and not in_double:
         if ch == '(':
            depth += 1
            buf.append(ch)
         elif ch == ')':
            depth = max(0, depth-1)
            buf.append(ch)
         elif ch == ',' and depth == 0:
            parts.append(''.join(buf))
            buf = []
         else:
            buf.append(ch)
      else:
         buf.append(ch)
      i += 1
   if buf:
      parts.append(''.join(buf))
   return parts


def parse_tptp(text: str) -> List[Dict[str, str]]:
   """Parse TPTP text and return a list of statement dicts."""
   clean = _strip_comments(text)
   return _find_statements(clean)


def parse_tptp_file(path: str) -> List[Dict[str, str]]:
   with open(path, 'r', encoding='utf-8') as f:
      return parse_tptp(f.read())


def _pretty_print(entries: List[Dict[str, str]]):
   for e in entries:
      print(f"{e['type']} {e['name']} ({e['role']}):")
      print('  ' + e['formula'].replace('\n', '\n  '))
      print()

def get_all_predicates_from_ast(ast: fof_parser.TreeNode) -> set[str]:
    predicates = set()
    if ast.type == fof_parser.TreeNodeType.PREDICATE:
        predicates.add(ast.value)
    for child in ast.children:
        predicates.update(get_all_predicates_from_ast(child))
    return predicates

def _get_all_formulas(entries):
    return [entry['formula'] for entry in entries] 

if __name__ == '__main__':

    print(parse_tptp("fof(not_filling_0,hypothesis, ~ holdsAt(filling,n0) )."))
    list = parse_tptp("fof(not_filling_0,hypothesis, ~ holdsAt(filling,n0) ).")
    formula = list[0]['formula']
    print(formula)
    ast = fof_parser.parse_axiom(formula)
    ast.print()

    predicates1 = get_all_predicates_from_ast(ast)
    print("Predicates found:", predicates1)
    predicates = set()
    csr_folder = "./TPTP-v9.2.1/Problems/CSR/"
    #  for every file in the CSR folder, parse and get the predicates, then print them out
    for file in os.listdir(csr_folder):
         if "+" in file:
             entries = parse_tptp_file(csr_folder + file)
             for entry in entries:
                 formula = entry['formula']
                 ast = fof_parser.parse_axiom(formula)
                 predicates.update(get_all_predicates_from_ast(ast))
                 predicates1 = get_all_predicates_from_ast(ast)
                 print(f"File: {file}, Formula: {entry['name']}, Predicates: {predicates1}")
    for predicate in sorted(predicates):
        print(predicate)

   #  entries = parse_tptp_file(csr_folder + "CSR001-1.p")
   #  _pretty_print(entries)

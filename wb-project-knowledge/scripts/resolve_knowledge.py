#!/usr/bin/env python3
"""Read original Org sources in a finite, edition-pinned local owner selection."""
import argparse
from contextlib import contextmanager
from functools import cached_property
import json
from pathlib import Path
import re
import sys

from project_knowledge import Invalid, digest, document, identity, local, read, relative, require

SCHEMA = 'wb.knowledge-selection.v1'
MAX_SOURCE = 2 * 1024 * 1024
MAX_REPLY = 256 * 1024
MAX_REQUEST = 16 * 1024
MAX_QUERIES = 16
MODES = ('metadata', 'related', 'checked-related', 'outline', 'section', 'search', 'original')


def allowed_route(route):
    require(all(p.casefold() != 'external_references' for p in Path(route).parts), 'Reserved route')
    return route


def sources(selection):
    require(isinstance(selection, dict) and set(selection) == {'schema','sources'} and
            selection['schema'] == SCHEMA, 'Unsupported selection')
    rows = selection['sources']
    require(isinstance(rows, list) and len(rows) <= 128, 'Invalid source selection')
    admitted = {}
    for row in rows:
        require(isinstance(row, dict) and set(row) == {'id','path','sha256','owner','related'}, 'Invalid source metadata')
        key = identity(row['id'])
        identity(row['owner'])
        allowed_route(relative(row['path']))
        require(row['path'].lower().endswith('.org') and isinstance(row['sha256'], str) and
                re.fullmatch('[a-f0-9]{64}',row['sha256']), 'Expected edition-pinned Org source')
        require(key not in admitted and isinstance(row['related'], list) and len(row['related']) <= 128,
                'Duplicate source or invalid relationship list')
        for other in row['related']:
            identity(other)
        admitted[key] = row
    return admitted


def sections(lines):
    """Match structural headings, retaining complete subtrees and literal blocks."""
    result, stack = [], []
    block = None
    for pos, line in enumerate(lines):
        line = line.rstrip('\r\n')
        if block:
            if re.fullmatch(r'\s*#\+end_'+re.escape(block)+r'\s*', line, re.I):
                block = None
            continue
        start = re.match(r'^\s*#\+begin_([\w-]+)(?:\s|$)', line, re.I)
        if start:
            block = start[1]
            continue
        match = re.match(r'^(\*+)\s+(.+)$', line)
        if not match:
            continue
        level = len(match[1])
        while stack and stack[-1]['level'] >= level:
            stack.pop()['end'] = pos
        title = match[2].strip()
        section = {'title':title, 'level':level, 'start':pos+1, 'end':len(lines),
                   'parents':[s['title'] for s in stack], 'ids':[]}
        cursor = pos+1
        while cursor < len(lines) and (not lines[cursor].strip() or
                re.match(r'^\s*(SCHEDULED|DEADLINE|CLOSED):', lines[cursor])):
            cursor += 1
        if cursor < len(lines) and lines[cursor].strip().upper() == ':PROPERTIES:':
            for n in range(cursor+1, len(lines)):
                prop = lines[n].strip()
                if prop.upper() == ':END:' or prop.startswith('*'):
                    break
                field = re.fullmatch(r':(?:CUSTOM_ID|ID):\s*(\S+)', prop, re.I)
                if field:
                    section['ids'].append(field[1])
        result.append(section)
        stack.append(section)
    return result


@contextmanager
def selected(root, selection_path):
    allowed_route(root)
    allowed_route(selection_path)
    policy = document(selection_path)
    yield sources(policy)
    require(document(selection_path) == policy, 'Selection changed during read')


class Source:
    """One verified edition. Parsed structure lives only for this invocation."""
    def __init__(self, root, row):
        self.row = row
        self.payload = read(local(root, row['path']), MAX_SOURCE)
        require(digest(self.payload) == row['sha256'], 'Source edition unavailable or changed')

    @cached_property
    def content(self):
        return self.payload.decode('utf-8')

    @cached_property
    def lines(self):
        return self.content.splitlines(keepends=True)

    @cached_property
    def outline(self):
        return sections(self.lines)

    def answer(self, mode, query, admitted):
        row = self.row
        result = {k:row[k] for k in ('id', 'path', 'sha256', 'owner')}
        if mode == 'related':
            result['related'] = [{k:admitted[other][k] for k in ('id','owner','sha256')}
                                 for other in row['related'] if other in admitted]
        elif mode == 'original':
            result['text'] = self.content
        elif mode == 'search':
            require(isinstance(query,str) and 0 < len(query) <= 256, 'Expected literal query')
            result['lines'] = [i for i,line in enumerate(self.lines,1) if query in line][:100]
        elif mode == 'outline':
            result['sections'] = self.outline
        elif mode == 'section':
            matches = [s for s in self.outline if query in s['ids'] or query == s['title']]
            require(len(matches) == 1, 'Missing or ambiguous section')
            section = matches[0]
            result.update(section=section, text=''.join(self.lines[section['start']-1:section['end']]))
        else:
            require(mode == 'metadata', 'Unknown retrieval mode')
        return result


def bounded(result):
    require(len(json.dumps(result,ensure_ascii=False).encode()) <= MAX_REPLY, 'Select a smaller structural unit')
    return result


class Reading:
    """Share observations only for the lifetime of one selected, local request."""

    def __init__(self, root, admitted, requested=()):
        self.root, self.admitted = root, admitted
        self.opened = {}
        self.requested = set(requested)
        self.checked = {}

    def open(self, key, *, keep=True):
        """Check membership before any probe. Cache a miss, never retry another path."""
        if key not in self.admitted or self.checked.get(key) is False:
            return None
        if key not in self.opened:
            try:
                source = Source(self.root, self.admitted[key])
            except (OSError, Invalid):
                self.checked[key] = False
                return None
            self.checked[key] = True
            # A neighbour check needs only the matching digest. Do not retain
            # up to 128 document bodies for a query requesting one short list.
            if not keep:
                return source
            self.opened[key] = source
        return self.opened[key]

    def answer(self, source, mode, query):
        """The old descriptor view stays available to its trusted local caller."""
        if mode != 'checked-related':
            return source.answer(mode, query, self.admitted)
        require(query is None, 'Unexpected query for this mode')
        result = source.answer('metadata', None, self.admitted)
        targets = []
        for key in dict.fromkeys(source.row['related']):
            if key not in self.admitted:
                continue
            if key not in self.checked:
                self.open(key, keep=key in self.requested)
            if self.checked.get(key):
                targets.append({k: self.admitted[key][k] for k in ('id', 'owner', 'sha256')})
        # A filtered result cannot support a negative claim or expose omissions.
        result.update(checked_related=targets, coverage='matching-selected-editions-only')
        return result


def resolve(root, selection_path, source, mode, query=None):
    with selected(root, selection_path) as admitted:
        if mode == 'checked-related':
            reading = Reading(root, admitted)
            origin = reading.open(source)
            require(origin is not None, 'Source unavailable')
            return bounded(reading.answer(origin, mode, query))
        require(source in admitted, 'Source unavailable in this selection')
        return bounded(Source(root, admitted[source]).answer(mode, query, admitted))


def discover(root, selection_path, term):
    identity(term)
    with selected(root, selection_path) as admitted:
        found = []
        for source, row in sorted(admitted.items()):
            if term in (source, row['owner']):
                try:
                    found.append(Source(root, row).answer('metadata', None, admitted))
                except (OSError, Invalid):
                    continue
        return bounded({'sources':found})


def resolve_batch(root, selection_path, requests):
    require(isinstance(requests,list) and 1 <= len(requests) <= MAX_QUERIES, 'Expected 1 to 16 independent queries')
    for item in requests:
        require(isinstance(item,dict) and {'source','mode'} <= item.keys() <= {'source','mode','query'},
                'Expected source, mode and optional query')
        identity(item['source'])
        require(item['mode'] in MODES, 'Unknown retrieval mode')
        if item['mode'] in ('section','search'):
            require(isinstance(item.get('query'),str) and item['query'], 'Expected query text')
        else:
            require('query' not in item, 'Unexpected query for this mode')
    with selected(root, selection_path) as admitted:
        reading = Reading(root, admitted, (item['source'] for item in requests))
        results = []
        for item in requests:
            source = reading.open(item['source'])
            if source is None:
                results.append({'status':'unavailable'})
                continue
            try:
                value = bounded(reading.answer(source, item['mode'], item.get('query')))
                results.append({'status':'ok','result':value})
            except (Invalid, UnicodeError):
                results.append({'status':'unresolved'})
        status = 'complete' if all(r['status']=='ok' for r in results) else 'partial'
        return bounded({'status':status, 'items':results})


def unique_fields(pairs):
    row = dict(pairs)
    require(len(row)==len(pairs), 'Duplicate request field')
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',required=True)
    parser.add_argument('--selection',required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--source')
    action.add_argument('--discover',metavar='ID_OR_OWNER',help='List readable pinned sources with this exact ID or owner')
    action.add_argument('--batch',action='store_true',help='Read an ordered JSON list of independent queries from stdin')
    parser.add_argument('--mode',choices=MODES)
    parser.add_argument('--query')
    args = parser.parse_args()
    try:
        if args.source is not None:
            result = resolve(args.root,args.selection,args.source,args.mode or 'metadata',args.query)
        else:
            require(args.mode is None and args.query is None, '--mode and --query belong to --source')
            if args.batch:
                payload = sys.stdin.buffer.read(MAX_REQUEST+1)
                require(len(payload)<=MAX_REQUEST, 'Batch request too large')
                result = resolve_batch(args.root,args.selection,json.loads(payload.decode('utf-8'),object_pairs_hook=unique_fields))
            else:
                result = discover(args.root,args.selection,args.discover)
    except (ValueError,OSError,KeyError,TypeError,RecursionError) as error:
        print(json.dumps({'status':'refused','reason':str(error) if isinstance(error,Invalid) else 'Source unavailable'}))
        return 2
    print(json.dumps(result,ensure_ascii=False))
    return 3 if args.batch and result['status']=='partial' else 0


if __name__ == '__main__':
    sys.exit(main())

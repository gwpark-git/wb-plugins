import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import subprocess

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import resolve_knowledge as resolver
from resolve_knowledge import resolve, Invalid


class SelectedOrg(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.policy=self.root/'selection.json'
        self.doc=self.root/'science.org'
        self.doc.write_text('* Theory\n:PROPERTIES:\n:CUSTOM_ID: proof\n:END:\nAssume x > 0.\n#+begin_src text\n* literal\n#+end_src\n** Bound\ny = log(x)\n* Other\n* Other\n')
        self.row=dict(id='science',owner='research',path='science.org',
                      sha256=hashlib.sha256(self.doc.read_bytes()).hexdigest(),related=['private'])
        self.select([self.row])

    def select(self, rows):
        self.policy.write_text(json.dumps({'schema':'wb.knowledge-selection.v1','sources':rows}))

    def get(self,mode,query=None):
        return resolve(self.root,self.policy,'science',mode,query)

    def test_subtree_semantics_and_ambiguous_titles(self):
        result=self.get('section','proof')
        self.assertEqual((1,10),(result['section']['start'],result['section']['end']))
        self.assertIn('Assume x > 0.',result['text'])
        self.assertIn('y = log(x)',result['text'])
        self.assertNotIn('* Other',result['text'])
        self.assertEqual(['Theory','Bound','Other','Other'],[r['title'] for r in self.get('outline')['sections']])
        self.assertEqual([],self.get('related')['related'])
        self.assertEqual([10],self.get('search','log(x)')['lines'])
        with self.assertRaises(Invalid):self.get('section','Other')

    def test_changed_moved_revoked_and_reserved(self):
        self.doc.rename(self.root/'new.org')
        self.select([dict(self.row,path='new.org')])
        self.assertEqual(self.row['sha256'],self.get('metadata')['sha256'])
        (self.root/'new.org').write_text('changed')
        with self.assertRaises(Invalid):self.get('original')
        self.select([])
        with self.assertRaisesRegex(Invalid,'unavailable in this selection'):self.get('outline')
        self.select([dict(self.row,path='external_references/sample.org')])
        with self.assertRaisesRegex(Invalid,'Reserved route'):self.get('metadata')
        (self.root/'link.org').symlink_to(self.root/'new.org')
        self.select([dict(self.row,path='link.org')])
        with self.assertRaises(Invalid):self.get('metadata')

    def test_batch_matches_source_and_shares_only_in_request(self):
        queries=[{'source':'science','mode':'section','query':'proof'},
                 {'source':'science','mode':'section','query':'Bound'}]
        expected=[self.get(i['mode'],i['query']) for i in queries]
        with patch.object(resolver,'read',wraps=resolver.read) as reader, patch.object(
                resolver,'sections',wraps=resolver.sections) as parser:
            response=resolver.resolve_batch(self.root,self.policy,queries)
            self.assertEqual('complete',response['status'])
            self.assertEqual(expected,[r['result'] for r in response['items']])
            self.assertEqual((1,1),(reader.call_count,parser.call_count))
        self.select([])
        response=resolver.resolve_batch(self.root,self.policy,queries)
        self.assertEqual([{'status':'unavailable'}]*2,response['items'])

    def test_discovery_checks_edition_and_omits_inaccessible_matches(self):
        bad=dict(self.row,id='obsolete',sha256='0'*64)
        self.select([bad,self.row])
        for term in ('research','science'):
            rows=resolver.discover(self.root,self.policy,term)['sources']
            self.assertEqual(['science'],[r['id'] for r in rows])
            self.assertNotIn('private',json.dumps(rows))
        self.assertEqual([],resolver.discover(self.root,self.policy,'obsolete')['sources'])
        self.assertEqual([],resolver.discover(self.root,self.policy,'private')['sources'])

    def test_selection_change_discards_all_results(self):
        changed={'schema':'wb.knowledge-selection.v1','sources':[]}
        prior=json.loads(self.policy.read_text())
        for action in (lambda:resolver.resolve_batch(self.root,self.policy,[{'source':'science','mode':'original'}]),
                       lambda:resolver.discover(self.root,self.policy,'science')):
            with patch.object(resolver,'document',side_effect=[prior,changed]),self.assertRaisesRegex(Invalid,'Selection changed'):
                action()

    def test_cli_partial_and_invalid_packets(self):
        cmd=[sys.executable,'-B',resolver.__file__,'--root',str(self.root),'--selection',str(self.policy),'--batch']
        def cli(text):
            p=subprocess.run(cmd,input=text,text=True,capture_output=True,check=False)
            return p.returncode,json.loads(p.stdout)
        queries=[dict(source='science',mode='section',query='Other'),dict(source='hidden',mode='original'),
                 dict(source='science',mode='metadata')]
        status,response=cli(json.dumps(queries))
        self.assertEqual(3,status)
        self.assertEqual(['unresolved','unavailable','ok'],[r['status'] for r in response['items']])
        for bad in ('[]','[{"source":"science","source":"bad","mode":"metadata"}]',
                    json.dumps([queries[-1]]*17),'x'*16385,json.dumps([dict(queries[-1],root='outside')])):
            self.assertEqual(2,cli(bad)[0])
        self.doc.write_text('a'*150_000)
        self.select([dict(self.row,sha256=hashlib.sha256(self.doc.read_bytes()).hexdigest())])
        status,reply=cli(json.dumps([dict(source='science',mode='original')]*2))
        self.assertEqual(2,status)
        self.assertNotIn('items',reply)

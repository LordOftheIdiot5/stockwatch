import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from git_integrity import review_store, ENV


class GitIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)/'repo'
        self.root.mkdir()
        self.git('init', '-q', '--object-format=sha1')
        self.file = self.root/'data.txt'
        self.file.write_text('base\n')
        self.git('add', '.')
        self.commit('base')
        self.base = self.git('rev-parse', 'HEAD')
        self.bt = self.git('rev-parse', 'HEAD^{tree}')
        self.file.write_text('new\n')
        self.git('add', '.')
        self.commit('head')
        self.head = self.git('rev-parse', 'HEAD')
        self.ht = self.git('rev-parse', 'HEAD^{tree}')
        self.gd = self.root/'.git'

    def git(self, *args):
        return subprocess.check_output(['/usr/bin/git', *args], cwd=self.root,
            env={**ENV, 'GIT_AUTHOR_NAME':'Test','GIT_AUTHOR_EMAIL':'test@example.invalid',
                 'GIT_COMMITTER_NAME':'Test','GIT_COMMITTER_EMAIL':'test@example.invalid'}, stderr=subprocess.PIPE).decode().strip()

    def commit(self, name):
        self.git('commit', '-qm', name)

    def check(self, expected='hold', **kw):
        r = review_store(self.root, **(dict(base=self.base, base_tree=self.bt, head=self.head, head_tree=self.ht)|kw))
        self.assertIs(r['authorizesExecution'], False)
        self.assertEqual(r['decision'], expected, r)
        return r

    def test_complete(self):
        self.check('verified_store_review')

    def test_graft(self):
        unrelated = self.git('commit-tree', self.ht, '-m', 'unrelated')
        self.git('checkout', '-q', '--detach', unrelated)
        self.check(head=unrelated)
        (self.gd/'info/grafts').write_text(unrelated+' '+self.base+'\n')
        self.assertEqual(self.check(head=unrelated)['reason'], 'unsupported_metadata')

    def test_missing_head_blob(self):
        oid=self.git('rev-parse','HEAD:data.txt')
        (self.gd/'objects'/oid[:2]/oid[2:]).unlink()
        self.check()

    def test_missing_ancestor_blob(self):
        oid=self.git('rev-parse',self.base+':data.txt')
        (self.gd/'objects'/oid[:2]/oid[2:]).unlink()
        self.check()

    def test_corrupt_object(self):
        oid=self.git('rev-parse','HEAD:data.txt')
        (self.gd/'objects'/oid[:2]/oid[2:]).write_bytes(b'broken')
        self.check()

    def test_alternates(self):
        (self.gd/'objects/info/alternates').write_text('/tmp/other\n')
        self.check()

    def test_http_alternates(self):
        (self.gd/'objects/info/http-alternates').write_text('https://example.invalid/\n')
        self.check()

    def test_shallow(self):
        (self.gd/'shallow').write_text(self.head+'\n')
        self.check()

    def test_promisor_config(self):
        self.git('config','remote.origin.promisor','true')
        self.check()

    def test_promisor_marker(self):
        (self.gd/'objects/pack/pack-fake.promisor').touch()
        self.check()

    def test_replacement_ref(self):
        self.git('replace',self.head,self.base)
        self.check()

    def test_packed_replacement_ref(self):
        self.git('replace',self.head,self.base)
        self.git('pack-refs','--all','--prune')
        shutil.rmtree(self.gd/'refs/replace',ignore_errors=True)
        self.check()

    def test_actual_head(self):
        self.git('checkout','-q','--detach',self.base)
        self.assertEqual(self.check()['reason'],'wrong_checkout_head')

    def test_wrong_tree_pin(self):
        self.check(head_tree=self.bt)

    def test_worktree_tamper_even_assume_unchanged(self):
        self.git('update-index','--assume-unchanged','data.txt')
        self.file.write_text('tampered\n')
        self.check()

    def test_missing_checkout(self):
        self.file.unlink()
        self.check()

    def test_untracked(self):
        (self.root/'extra').write_text('untrusted')
        self.check()

    def test_symlink(self):
        self.file.unlink()
        self.file.symlink_to('/dev/null')
        self.check()

    def test_mode(self):
        self.file.chmod(0o755)
        self.check()

    def test_git_config_include(self):
        self.git('config','include.path','/tmp/other-config')
        self.check()

    def test_git_metadata_symlink(self):
        (self.gd/'info/extra').symlink_to('/dev/null')
        self.check()

    def test_shared_metadata_inode(self):
        os.link(self.gd/'config',Path(self.tmp.name)/'config-link')
        self.check()

    def test_environment_override_ignored(self):
        from unittest.mock import patch
        with patch.dict(os.environ,{'GIT_DIR':'/not-this-repo','GIT_OBJECT_DIRECTORY':'/missing','GIT_CONFIG_COUNT':'1','GIT_CONFIG_KEY_0':'core.bare','GIT_CONFIG_VALUE_0':'true'}):
            self.check('verified_store_review')

    def test_index_tree_mismatch(self):
        self.git('update-index','--cacheinfo','100644,'+self.git('rev-parse',self.base+':data.txt')+',data.txt')
        self.assertEqual(self.check()['reason'],'index_tree_mismatch')

    def test_missing_parent_commit(self):
        (self.gd/'objects'/self.base[:2]/self.base[2:]).unlink()
        self.check()

    def test_missing_tree(self):
        (self.gd/'objects'/self.ht[:2]/self.ht[2:]).unlink()
        self.check()

    def test_invalid_root(self):
        r=review_store(None,base=self.base,base_tree=self.bt,head=self.head,head_tree=self.ht)
        self.assertEqual(r['decision'],'hold')
        self.assertIs(r['authorizesExecution'],False)

    def test_nested_git(self):
        (self.root/'nested/.git').mkdir(parents=True)
        self.check()

    def test_packed_complete(self):
        self.git('gc','--prune=now')
        self.check('verified_store_review')


if __name__=='__main__':
    unittest.main()

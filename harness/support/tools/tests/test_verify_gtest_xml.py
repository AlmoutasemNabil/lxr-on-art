#!/usr/bin/env python3
"""Synthetic evidence only; never compile or execute ART/gtest binaries."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

HELPER = Path(__file__).resolve().parents[1] / 'verify-gtest-xml.py'
spec = importlib.util.spec_from_file_location('verify_gtest_xml', HELPER)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)
NAMES = ['PassingTest.Works', *verify.HOST_SKIP_LINES]
# Independent fixture inventory, transcribed from the exported patch's TEST/TEST_F
# declarations rather than generated from the verifier's policy under test.
CENSUS_FIXTURES = {
    'art_rc_root_adapter_tests': [
        'ArtRcRootAdapterTest.NativeIdentityPreservesValueAndAdjacentWords',
        'ArtRcRootAdapterTest.NativeRemapCompletesBeforeReturnAndPreservesCanaries',
        'ArtRcRootAdapterTest.CompressedWritebackTouchesExactlyFourBytes',
        'ArtRcRootAdapterTest.ReusedCallbackLocalCopiesBackEachDistinctValue',
        'ArtRcRootAdapterTest.DuplicateSlotVisitsObservePriorSynchronousWrite',
        'ArtRcRootAdapterTest.ActualClassTableTemporaryRootPreservesHashAndWritesBack',
        'ArtRcRootAdapterTest.ActualClassTableIdentityPreservesEntireTaggedWord',
        'ArtRcRootAdapterTest.ActualDexCachePairVisitorCopiesBackObjectAndKeepsIndex',
        'ArtRcRootAdapterTest.ActualHandleScopeRemapsOnlyPrivateHandleSlots',
        'ArtRcRootAdapterTest.RejectionKeepsFailedSlotAndStopsLaterTransformations',
        'ArtRcRootAdapterTest.StrongRootNullnessCannotChange',
        'ArtRcRootAdapterTest.CompressedReplacementCannotTruncateHighAddress',
    ],
    'art_rc_graph_tests': [
        'RcGraphAnalyzerTest.EmptyAndInvalidInputs',
        'RcGraphAnalyzerTest.ExactCountsAndCycleDescendants',
        'RcGraphAnalyzerTest.ByteAccountingBoundaries',
        'RcGraphAnalyzerTest.ExhaustiveSmallGraphs',
        'RcGraphAnalyzerTest.RandomMultigraphsAndMutations',
        'RcGraphAnalyzerTest.DeepGraphsAreStackSafe',
        'SnapshotBufferTest.MappingBoundsOrderingAndCompleteness',
    ],
    'art_rc_snapshot_tests': [
        'ArtRcSnapshotTest.CapturesActualRuntimeHeap',
        'ArtRcSnapshotTest.CapacityFailureReleasesSuspensionAndGcScopes',
        'ArtRcSnapshotTest.RejectsRunnableCallerBeforeTakingLocks',
    ],
}


def census_evidence(names, outcome=None):
    """Produce internally consistent XML/logs, including deliberately incomplete discovery."""
    outcome = outcome or {}
    groups = {}
    root = ET.Element('testsuites', tests=str(len(names)), failures='0', errors='0')
    passed, skipped, disabled = [], [], []
    for name in names:
        suite_name, case_name = name.split('.')
        if suite_name not in groups:
            groups[suite_name] = ET.SubElement(root, 'testsuite', name=suite_name,
                                               tests='0', failures='0', errors='0')
        suite = groups[suite_name]
        suite.set('tests', str(int(suite.get('tests')) + 1))
        result = outcome.get(name, 'passed')
        case = ET.SubElement(suite, 'testcase', classname=suite_name, name=case_name,
                             status='run', result='completed')
        if result in ('skipped', 'skip-result-only'):
            case.set('result', 'skipped')
            if result == 'skipped':
                ET.SubElement(case, 'skipped', message='synthetic skipped census case')
            skipped.append(name)
        elif result in ('disabled', 'suppressed'):
            case.set('status', 'notrun' if result == 'disabled' else 'run')
            case.set('result', 'suppressed')
            disabled.append(name)
        else:
            passed.append(name)
    root.set('disabled', str(len(disabled)))
    root.set('skipped', str(len(skipped)))
    active = [name for name in names if name not in disabled]
    lines = [f'[==========] Running {len(active)} tests from {len(groups)} test suites{{jobs}}.']
    for name in active:
        lines.append('[ RUN      ] ' + name)
        lines.append(('[  SKIPPED ] ' if name in skipped else '[       OK ] ') + name + ' (1 ms)')
    lines += [f'[==========] {len(active)} tests from {len(groups)} test suites ran. (10 ms total)',
              f'[  PASSED  ] {len(passed)} tests.']
    if skipped:
        lines += [f'[  SKIPPED ] {len(skipped)} tests, listed below:']
        lines += ['[  SKIPPED ] ' + name for name in skipped]
    if disabled:
        lines.append(f'  YOU HAVE {len(disabled)} DISABLED TESTS')
    return root, '\n'.join(lines) + '\n'


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='gtest-evidence-fixture-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.out = self.base / 'out'
        self.packaging = self.out / 'host/linux-x86/obj/PACKAGING/art-host-gtest_intermediates'
        self.packaging.mkdir(parents=True)
        self.module = 'art_runtime_tests'
        self.receipt_path = self.base / 'receipt.json'
        self.record_path = self.base / 'run-record.json'
        self.xmls, self.logs = {}, {}
        self.receipt = {'schema': 1, 'module': self.module, 'out_dir': str(self.out),
                        'packaging_dir': str(self.packaging),
                        'expected_files': [str(self.packaging / f'{self.module}{bits}.xml') for bits in (32, 64)],
                        'prepared_at_ns': time.time_ns() - 1_000_000_000, 'prior_records': []}
        self.record = {'schema': 1, 'module': self.module, 'out_dir': str(self.out), 'runs': []}
        for bits in (32, 64):
            xml = self.packaging / f'{self.module}{bits}.xml'
            log = self.base / f'{bits}.log'
            root = ET.Element('testsuites', tests='3', failures='0', errors='0', disabled='0')
            for name in NAMES:
                suite, case_name = name.split('.')
                skipped = name in verify.HOST_SKIP_LINES
                testsuite = ET.SubElement(root, 'testsuite', name=suite, tests='1',
                                          failures='1' if skipped else '0', errors='0', disabled='0')
                case = ET.SubElement(testsuite, 'testcase', classname=suite, name=case_name, status='run')
                if skipped:
                    ET.SubElement(case, 'failure', type='', message=self.marker(name))
            self.xmls[bits] = root
            self.logs[bits] = self.make_log()
            binary = self.out / 'host/linux-x86' / ('nativetest' if bits == 32 else 'nativetest64') / self.module / self.module
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'synthetic binary identity; never executed')
            self.record['runs'].append({'bits': bits, 'argv': [str(binary), '-j4', '--gtest_color=no',
                                        '--gtest_print_time=1', f'--gtest_output=xml:{xml}'],
                                       'cwd': str(self.base), 'env': {}, 'exit_code': 0,
                                       'started_ns': self.receipt['prepared_at_ns'] + 1,
                                       'ended_ns': time.time_ns(),
                                       'xml': {'path': str(xml)}, 'log': {'path': str(log)}})
        self.write()

    def marker(self, name):
        return f'{verify.SKIP_SOURCE}:({verify.HOST_SKIP_LINES[name]}) Skipped\nWARNING: TEST DISABLED FOR HOST\n'

    def make_log(self):
        lines = ['[==========] Running 3 tests from 3 test suites (4 jobs).']
        for name in NAMES:
            lines.append('[ RUN      ] ' + name)
            if name in verify.HOST_SKIP_LINES:
                lines.append(self.marker(name).rstrip())
                lines.append('[  SKIPPED ] ' + name + ' (1 ms)')
            else:
                lines.append('[       OK ] ' + name + ' (1 ms)')
        lines += ['[==========] 3 tests from 3 test suites ran. (3 ms total)',
                  '[  PASSED  ] 1 test.', '[  SKIPPED ] 2 tests, listed below:']
        lines += ['[  SKIPPED ] ' + name for name in verify.HOST_SKIP_LINES]
        return '\n'.join(lines) + '\n'

    def write(self):
        self.receipt_path.write_text(json.dumps(self.receipt))
        self.record['fresh_receipt'] = {'path': str(self.receipt_path), 'sha256': verify.digest(self.receipt_path)}
        for run in self.record['runs']:
            bits = run['bits']
            if bits not in self.xmls:
                continue
            ET.ElementTree(self.xmls[bits]).write(run['xml']['path'])
            Path(run['log']['path']).write_text(self.logs[bits])
            run['xml']['sha256'] = verify.digest(Path(run['xml']['path']))
            run['log']['sha256'] = verify.digest(Path(run['log']['path']))
        self.record_path.write_text(json.dumps(self.record))

    def check(self):
        return verify.verify(self.out, self.module, run_record=self.record_path)

    def rejected(self, pattern=None):
        self.write()
        with self.assertRaisesRegex((ValueError, KeyError), pattern or '.'):
            self.check()

    def test_two_known_skips_are_counted_separately_from_passed(self):
        results = self.check()
        self.assertEqual([(r['passed'], r['skipped'], r['disabled']) for r in results], [(1, 2, 0)] * 2)
        self.assertEqual([r['corroborated_serialized_skips'] for r in results], [2, 2])

    def test_plain_success_needs_no_exception_or_run_record(self):
        root = ET.Element('testsuites', tests='1', failures='0', errors='0')
        suite = ET.SubElement(root, 'testsuite', name='PassingTest', tests='1', failures='0', errors='0')
        ET.SubElement(suite, 'testcase', classname='PassingTest', name='Works', status='run')
        for bits in (32, 64):
            self.xmls[bits] = root
        self.write()
        result = verify.verify(self.out, self.module, fresh_receipt=self.receipt_path)
        self.assertEqual([r['passed'] for r in result], [1, 1])

    def test_default_print_time_is_accepted_when_log_has_timed_results(self):
        for run in self.record['runs']:
            run['argv'].remove('--gtest_print_time=1')
        self.write()
        self.assertEqual([r['passed'] for r in self.check()], [1, 1])

    def test_explicit_disabled_print_time_rejected(self):
        run = self.record['runs'][1]
        run['argv'][run['argv'].index('--gtest_print_time=1')] = '--gtest_print_time=0'
        self.rejected('per-ISA')

    def test_duplicate_print_time_rejected(self):
        self.record['runs'][1]['argv'].append('--gtest_print_time=1')
        self.rejected('per-ISA')

    def census_fixture(self, module, names=None, outcome=None):
        self.module = module
        self.receipt['module'] = self.module
        self.receipt['expected_files'] = [str(self.packaging / f'{self.module}{bits}.xml') for bits in (32, 64)]
        self.record['module'] = self.module
        root, log = census_evidence(CENSUS_FIXTURES[module] if names is None else names, outcome)
        isolated = module in ('art_rc_snapshot_tests', 'art_rc_root_adapter_tests')
        for run in self.record['runs']:
            bits = run['bits']
            xml = self.packaging / f'{self.module}{bits}.xml'
            binary = self.out / 'host/linux-x86' / ('nativetest' if bits == 32 else 'nativetest64') / self.module / self.module
            run['argv'] = [str(binary)] + (['-j4'] if isolated else []) + [
                '--gtest_color=no', '--gtest_print_time=1', f'--gtest_output=xml:{xml}']
            run['xml'] = {'path': str(xml)}
            self.xmls[bits] = ET.fromstring(ET.tostring(root))
            self.logs[bits] = log.format(jobs=' (4 jobs)' if isolated else '')

    def graph_fixture(self):
        self.census_fixture('art_rc_graph_tests')

    def test_stock_graph_runner_has_source_reviewed_header(self):
        self.graph_fixture(); self.write()
        self.assertEqual([r['passed'] for r in self.check()], [7, 7])

    def test_stock_graph_runner_rejects_isolated_job_option(self):
        self.graph_fixture()
        self.record['runs'][1]['argv'].append('-j4')
        self.rejected('per-ISA')

    def test_stock_graph_runner_rejects_isolated_header(self):
        self.graph_fixture()
        self.logs[64] = self.logs[64].replace('2 test suites.\n', '2 test suites (4 jobs).\n')
        self.rejected('complete stock')

    def test_full_census_inventories_pass_on_both_architectures(self):
        for module, names in CENSUS_FIXTURES.items():
            with self.subTest(module=module):
                self.census_fixture(module); self.write()
                self.assertEqual([(r['passed'], r['skipped'], r['disabled']) for r in self.check()],
                                 [(len(names), 0, 0)] * 2)

    def test_zero_census_discovery_rejected(self):
        for module in CENSUS_FIXTURES:
            with self.subTest(module=module):
                self.census_fixture(module, []); self.rejected('no passed tests')

    def test_partial_census_discovery_with_consistent_log_rejected(self):
        for module, names in CENSUS_FIXTURES.items():
            with self.subTest(module=module):
                self.census_fixture(module, names[:1]); self.rejected('inventory mismatch')

    def test_one_missing_census_identity_rejected(self):
        for module, names in CENSUS_FIXTURES.items():
            with self.subTest(module=module):
                self.census_fixture(module, names[:-1]); self.rejected('inventory mismatch')

    def test_extra_census_identity_rejected(self):
        for module, names in CENSUS_FIXTURES.items():
            with self.subTest(module=module):
                self.census_fixture(module, names + ['UnexpectedTest.Extra'])
                self.rejected('inventory mismatch')

    def test_wrong_census_identity_with_expected_total_rejected(self):
        for module, names in CENSUS_FIXTURES.items():
            with self.subTest(module=module):
                self.census_fixture(module, names[:-1] + ['UnexpectedTest.Replacement'])
                self.rejected('inventory mismatch')

    def test_skipped_census_identity_rejected(self):
        for module, names in CENSUS_FIXTURES.items():
            for outcome in ('skipped', 'skip-result-only'):
                with self.subTest(module=module, outcome=outcome):
                    self.census_fixture(module, outcome={names[-1]: outcome})
                    self.rejected('every census testcase to pass')

    def test_disabled_census_identity_rejected(self):
        for module, names in CENSUS_FIXTURES.items():
            for outcome in ('disabled', 'suppressed'):
                with self.subTest(module=module, outcome=outcome):
                    self.census_fixture(module, outcome={names[-1]: outcome})
                    self.rejected('every census testcase to pass')

    def test_additional_disabled_census_identity_excluded_from_xml_rejected(self):
        for module in CENSUS_FIXTURES:
            with self.subTest(module=module):
                self.census_fixture(module)
                self.logs[64] += '\n  YOU HAVE 1 DISABLED TEST\n'
                self.rejected('census run excludes disabled')

    def test_census_inventory_is_required_without_a_run_record_too(self):
        for module, names in CENSUS_FIXTURES.items():
            with self.subTest(module=module):
                self.census_fixture(module, names[:1]); self.write()
                with self.assertRaisesRegex(ValueError, 'inventory mismatch'):
                    verify.verify(self.out, self.module, fresh_receipt=self.receipt_path)

    def test_runtime_rejects_stock_header(self):
        self.logs[64] = self.logs[64].replace(' (4 jobs).', '.')
        self.rejected('complete isolated')

    def test_disabled_excluded_from_isolated_xml_reported_separately(self):
        self.logs[64] += '\n  YOU HAVE 1 DISABLED TEST\n'
        self.write()
        results = self.check()
        self.assertEqual(results[1]['excluded_disabled'], 1)
        self.assertEqual((results[1]['passed'], results[1]['skipped'], results[1]['disabled']), (1, 2, 0))

    def test_duplicate_excluded_disabled_footer_rejected(self):
        self.logs[64] += '\n  YOU HAVE 1 DISABLED TEST\n  YOU HAVE 1 DISABLED TEST\n'
        self.rejected('excluded-disabled')

    def test_skip_exception_requires_record(self):
        with self.assertRaisesRegex(ValueError, 'Uncorroborated'):
            verify.verify(self.out, self.module, fresh_receipt=self.receipt_path)

    def test_root_failures_never_overridden(self):
        self.xmls[64].set('failures', '1')
        self.rejected('actual failures')

    def test_suite_failure_count_must_equal_known_serialization(self):
        self.xmls[64].find('testsuite').set('failures', '1')
        self.rejected('suite failure')

    def test_unknown_failure_with_spoofed_host_marker_rejected(self):
        case = self.xmls[64].find('testsuite/testcase')
        ET.SubElement(case, 'failure', type='', message=self.marker(NAMES[1]))
        self.rejected('Uncorroborated')

    def test_known_name_without_exact_source_marker_rejected(self):
        self.xmls[64].findall('testsuite/testcase/failure')[0].set('message', 'Skipped WARNING: TEST DISABLED FOR HOST')
        self.rejected('Uncorroborated')

    def test_wrong_source_line_rejected(self):
        self.xmls[64].findall('testsuite/testcase/failure')[0].set('message', self.marker(NAMES[1]).replace('(438)', '(439)'))
        self.rejected('Uncorroborated')

    def test_known_name_with_additional_assertion_failure_rejected(self):
        failure = self.xmls[64].findall('testsuite/testcase/failure')[0]
        failure.set('message', self.marker(NAMES[1]) + 'Failure in test ' + NAMES[1])
        self.rejected('Uncorroborated')

    def test_skip_exception_does_not_apply_to_other_modules(self):
        path = Path(self.record['runs'][1]['xml']['path'])
        with self.assertRaisesRegex(ValueError, 'Uncorroborated'):
            verify.validate_xml(path, 'another_module', self.logs[64])

    def test_all_skipped_never_counts_as_passed(self):
        root = self.xmls[64]
        root.remove(root.find('testsuite')); root.set('tests', '2')
        self.rejected('no passed tests')

    def test_unknown_error_element_rejected(self):
        ET.SubElement(self.xmls[64].find('testsuite/testcase'), 'error', message='actual error')
        self.rejected('testcase error')

    def test_duplicate_testcase_identity_rejected(self):
        first, second = self.xmls[64].findall('testsuite/testcase')[:2]
        second.set('classname', first.get('classname')); second.set('name', first.get('name'))
        self.rejected('duplicate')

    def test_root_count_mismatch_rejected(self):
        self.xmls[64].set('tests', '100')
        self.rejected('root test count')

    def test_missing_child_skip_marker_rejected(self):
        self.logs[64] = self.logs[64].replace(self.marker(NAMES[1]), '')
        self.rejected('source-backed')

    def test_summary_marker_alone_cannot_forge_skip(self):
        self.logs[64] = self.logs[64].replace('[  SKIPPED ] ' + NAMES[1] + ' (1 ms)', '[       OK ] ' + NAMES[1] + ' (1 ms)')
        self.rejected('passed cases disagree')

    def test_wrong_skip_name_in_summary_rejected(self):
        self.logs[64] = self.logs[64].replace('[  SKIPPED ] ' + NAMES[1] + '\n', '[  SKIPPED ] Unknown.Test\n')
        self.rejected('skipped summary')

    def test_duplicate_summary_skip_rejected(self):
        self.logs[64] += '[  SKIPPED ] ' + NAMES[1] + '\n'
        self.rejected('skipped summary')

    def test_missing_footer_rejected(self):
        self.logs[64] = self.logs[64].replace('[==========] 3 tests from 3 test suites ran. (3 ms total)\n', '')
        self.rejected('complete isolated')

    def test_duplicate_invocation_rejected(self):
        self.logs[64] += self.logs[64]
        self.rejected('complete isolated')

    def test_wrong_passed_summary_rejected(self):
        self.logs[64] = self.logs[64].replace('[  PASSED  ] 1 test.', '[  PASSED  ] 3 tests.')
        self.rejected('passed summary')

    def test_failed_log_marker_rejected_even_with_zero_exit(self):
        self.logs[64] += '[  FAILED  ] Unknown.Test\n'
        self.rejected('failed/timed-out')

    def test_nonzero_exit_rejected(self):
        self.record['runs'][1]['exit_code'] = 1
        self.rejected('exit successfully')

    def test_missing_architecture_rejected(self):
        self.record['runs'].pop()
        self.rejected('exactly one')

    def test_duplicate_architecture_rejected(self):
        self.record['runs'][1]['bits'] = 32
        self.rejected('exactly one')

    def test_wrong_isa_binary_rejected(self):
        self.record['runs'][1]['argv'][0] = self.record['runs'][0]['argv'][0]
        self.rejected('per-ISA')

    def test_filter_argument_rejected(self):
        self.record['runs'][1]['argv'].append('--gtest_filter=PassingTest.*')
        self.rejected('per-ISA')

    def test_shard_environment_rejected(self):
        self.record['runs'][1]['env']['GTEST_TOTAL_SHARDS'] = '2'
        self.rejected('unverified gtest overrides')

    def test_execution_wrapper_must_include_exact_payload(self):
        self.record['runs'][1]['execution_argv'] = ['true']
        self.rejected('recorded gtest payload')

    def test_stale_xml_rejected_even_when_rehashed(self):
        self.write()
        xml = Path(self.record['runs'][1]['xml']['path'])
        os.utime(xml, ns=(1, 1))
        with self.assertRaisesRegex(ValueError, 'predates'):
            self.check()

    def test_xml_hash_tampering_rejected(self):
        with Path(self.record['runs'][1]['xml']['path']).open('a') as stream:
            stream.write(' ')
        with self.assertRaisesRegex(ValueError, 'xml hash mismatch'):
            self.check()

    def test_log_hash_tampering_rejected(self):
        with Path(self.record['runs'][1]['log']['path']).open('a') as stream:
            stream.write('forged post-run marker')
        with self.assertRaisesRegex(ValueError, 'log hash mismatch'):
            self.check()

    def test_receipt_hash_tampering_rejected(self):
        self.receipt_path.write_text(self.receipt_path.read_text() + ' ')
        with self.assertRaisesRegex(ValueError, 'receipt hash/path mismatch'):
            self.check()

    def test_stale_execution_timestamp_rejected(self):
        self.record['runs'][1]['started_ns'] = self.receipt['prepared_at_ns'] - 1
        self.rejected('timestamps')

    def test_symlink_log_rejected(self):
        log = Path(self.record['runs'][1]['log']['path'])
        copy_path = log.with_suffix('.saved'); log.rename(copy_path); log.symlink_to(copy_path)
        with self.assertRaisesRegex(ValueError, 'regular evidence'):
            self.check()

    def test_wrong_explicit_receipt_rejected(self):
        with self.assertRaisesRegex(ValueError, 'receipt path mismatch'):
            verify.verify(self.out, self.module, self.base / 'different.json', self.record_path)


if __name__ == '__main__':
    unittest.main()

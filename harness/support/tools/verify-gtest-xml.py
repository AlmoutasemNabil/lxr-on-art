#!/usr/bin/env python3
"""Require successful host gtest XML and corroborate isolated-runner skip bugs.

Only the two pinned ART host-disabled profile-image tests can have a <failure>
reclassified as skipped. This requires a fresh, hash-bound, successful run record
and exact corresponding child/summary log entries. Skips never count as passes.
See system/testing/gtest_extras/gtest_isolated/Isolate.cpp:692,722,739-743 and
art/runtime/gc/space/image_space_test.cc:438,492 at ART revision
6484611fd45e69db9f33f98bfd6864014b030ecf. No XML is rewritten.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import xml.etree.ElementTree as ET


HOST_SKIP_LINES = {
    'ImageSpaceLoadingSingleComponentWithProfilesTest.Test': 438,
    'ImageSpaceLoadingMultipleComponentsWithProfilesTest.Test': 492,
}
SKIP_SOURCE = 'art/runtime/gc/space/image_space_test.cc'
# The graph test uses art_test_defaults/stock gtest_main. Runtime and snapshot
# use art_gtest_defaults and libartd-gtest's isolated runner.
RUNNER_STYLES = {'art_runtime_tests': 'isolated', 'art_rc_snapshot_tests': 'isolated',
                 'art_rc_graph_tests': 'stock', 'art_rc_root_adapter_tests': 'isolated'}
# Exact registrations in standalone research test modules (census and native
# synchronous root adapter). XML/log agreement alone
# cannot detect a binary that discovers only a subset of its intended tests.
CENSUS_CASES = {
    'art_rc_root_adapter_tests': frozenset({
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
    }),
    'art_rc_graph_tests': frozenset({
        'RcGraphAnalyzerTest.EmptyAndInvalidInputs',
        'RcGraphAnalyzerTest.ExactCountsAndCycleDescendants',
        'RcGraphAnalyzerTest.ByteAccountingBoundaries',
        'RcGraphAnalyzerTest.ExhaustiveSmallGraphs',
        'RcGraphAnalyzerTest.RandomMultigraphsAndMutations',
        'RcGraphAnalyzerTest.DeepGraphsAreStackSafe',
        'SnapshotBufferTest.MappingBoundsOrderingAndCompleteness',
    }),
    'art_rc_snapshot_tests': frozenset({
        'ArtRcSnapshotTest.CapturesActualRuntimeHeap',
        'ArtRcSnapshotTest.CapacityFailureReleasesSuspensionAndGcScopes',
        'ArtRcSnapshotTest.RejectsRunnableCallerBeforeTakingLocks',
    }),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Expected regular evidence file: {path}')
    return path


def natural(value, label):
    if not isinstance(value, str) or re.fullmatch(r'0|[1-9][0-9]*', value) is None:
        raise ValueError(f'Invalid {label} count: {value!r}')
    return int(value)


def skip_message(name, text):
    line = HOST_SKIP_LINES[name]
    marker = rf'(?<!\S){re.escape(SKIP_SOURCE)}:\({line}\) Skipped\s+WARNING: TEST DISABLED FOR HOST(?:\s|$)'
    return len(re.findall(marker, text)) == 1 and 'Failure in test ' not in text


def load_receipt(path, out, module, packaging, expected):
    receipt = json.loads(regular(path).read_text())
    if (type(receipt) is not dict or type(receipt.get('schema')) is not int
            or receipt['schema'] != 1 or receipt.get('module') != module
            or receipt.get('out_dir') != str(out)
            or receipt.get('packaging_dir') != str(packaging)
            or receipt.get('expected_files') != [str(p) for p in expected]):
        raise ValueError('fresh-run receipt does not match this output directory/module')
    prepared = receipt.get('prepared_at_ns')
    if type(prepared) is not int or not 0 < prepared <= time.time_ns():
        raise ValueError('invalid fresh-run preparation timestamp')
    for prior in receipt.get('prior_records', []):
        archived = regular(Path(prior['archived_as']))
        if digest(archived) != prior['sha256']:
            raise ValueError(f'Preserved prior XML hash mismatch: {archived}')
    return prepared


def load_runs(record, out, module, expected, receipt_path, prepared):
    if (type(record) is not dict or type(record.get('schema')) is not int
            or record['schema'] != 1 or record.get('module') != module
            or record.get('out_dir') != str(out)):
        raise ValueError('run record does not match output directory/module')
    if module not in RUNNER_STYLES:
        raise ValueError('run record module has no source-reviewed runner policy')
    receipt = record['fresh_receipt']
    if (Path(receipt['path']).resolve() != receipt_path.resolve()
            or receipt['sha256'] != digest(receipt_path)):
        raise ValueError('run record freshness receipt hash/path mismatch')
    runs = record['runs']
    if (type(runs) is not list or len(runs) != 2
            or any(type(run.get('bits')) is not int for run in runs)
            or sorted(run['bits'] for run in runs) != [32, 64]):
        raise ValueError('run record requires exactly one 32-bit and one 64-bit run')
    logs = {}
    for run in runs:
        bits = run['bits']
        if type(run.get('exit_code')) is not int or run['exit_code'] != 0:
            raise ValueError(f'{bits}-bit gtest process did not exit successfully')
        start, end = run.get('started_ns'), run.get('ended_ns')
        if type(start) is not int or type(end) is not int or not prepared <= start <= end <= time.time_ns():
            raise ValueError('run record has invalid/stale execution timestamps')
        xml = expected[0 if bits == 32 else 1]
        for name in ('xml', 'log'):
            item = run[name]
            path = regular(Path(item['path']))
            if not path.is_absolute() or (name == 'xml' and path != xml):
                raise ValueError('run record XML/log path mismatch')
            if digest(path) != item['sha256']:
                raise ValueError(f'run record {name} hash mismatch: {path}')
            if path.stat().st_mtime_ns < prepared:
                raise ValueError(f'run record {name} predates fresh preparation: {path}')
        argv = run['argv']
        if type(argv) is not list or not argv or any(type(arg) is not str for arg in argv):
            raise ValueError('run record has invalid command arguments')
        binary = Path(argv[0])
        native = out / 'host/linux-x86' / ('nativetest64' if bits == 64 else 'nativetest')
        print_flags = [arg for arg in argv if arg.startswith('--gtest_print_time')]
        if (not binary.is_absolute() or binary.name != module or native not in binary.parents
                or [arg for arg in argv if arg.startswith('--gtest_output')] != [f'--gtest_output=xml:{xml}']
                or [arg for arg in argv if arg.startswith('--gtest_color')] != ['--gtest_color=no']
                or print_flags not in ([], ['--gtest_print_time=1'])
                or (RUNNER_STYLES[module] == 'stock' and any(arg.startswith('-j') for arg in argv[1:]))
                or any(arg.startswith(('--gtest_filter', '--gtest_repeat', '--gtest_list_tests',
                                       '--gtest_also_run_disabled_tests')) for arg in argv)):
            raise ValueError('run record command is not the expected complete per-ISA gtest run')
        execution = run.get('execution_argv', argv)
        if (type(execution) is not list or len(execution) < len(argv)
                or execution[-len(argv):] != argv):
            raise ValueError('execution command does not contain the recorded gtest payload')
        env = run['env']
        if (type(env) is not dict or any(type(k) is not str or type(v) is not str for k, v in env.items())
                or any(k.startswith('GTEST_') for k in env)):
            raise ValueError('run environment contains unverified gtest overrides')
        if not Path(run['cwd']).is_absolute():
            raise ValueError('run record cwd must be absolute')
        log = Path(run['log']['path'])
        if any(prior['path'] == log for prior in logs.values()):
            raise ValueError('32-bit and 64-bit runs must have separate logs')
        logs[bits] = {'path': log, 'text': log.read_text()}
    return logs


def parse_log(text, expected_names, passed, skipped, translated, suites, module):
    """Validate one gtest_isolated invocation, including its child result blocks."""
    lines = text.splitlines()
    style = RUNNER_STYLES[module]
    header = re.compile(r'^\[==========\] Running (\d+) tests? from (\d+) test suites?'
                        + (r' \(\d+ jobs?\)\.$' if style == 'isolated' else r'\.$'))
    footer = re.compile(r'^\[==========\] (\d+) tests? from (\d+) test suites? ran\. \(\d+ ms total\)$')
    headers = [(i, header.fullmatch(line)) for i, line in enumerate(lines) if header.fullmatch(line)]
    footers = [(i, footer.fullmatch(line)) for i, line in enumerate(lines) if footer.fullmatch(line)]
    if len(headers) != 1 or len(footers) != 1 or headers[0][0] >= footers[0][0]:
        raise ValueError(f'execution log lacks one complete {style} gtest invocation')
    begin, end = headers[0][0], footers[0][0]
    for _, match in headers + footers:
        if (int(match[1]), int(match[2])) != (len(expected_names), suites):
            raise ValueError('execution log test/suite totals disagree with XML')
    if re.search(r'^\[\s*(?:FAILED|TIMEOUT)\s*\]', text, re.MULTILINE):
        raise ValueError('execution log reports a failed/timed-out test')
    current, body, results = None, [], {}
    for line in lines[begin + 1:end]:
        run = re.fullmatch(r'\[ RUN      \] (\S+)', line)
        done = re.fullmatch(r'\[(       OK |  SKIPPED )\] (\S+) \(\d+ ms\)', line)
        if run:
            if current is not None or run[1] in results or run[1] not in expected_names:
                raise ValueError('execution log contains duplicate/unknown/nested test starts')
            current, body = run[1], []
        elif done:
            name = done[2]
            if name != current:
                raise ValueError('execution log result does not match its test start')
            result = 'skipped' if 'SKIPPED' in done[1] else 'passed'
            if result == 'skipped' and name in translated and not skip_message(name, '\n'.join(body)):
                raise ValueError('execution log skip lacks exact source-backed host-disable evidence')
            results[name] = result
            current = None
        elif current is not None:
            body.append(line)
    if current is not None or set(results) != expected_names:
        raise ValueError('execution log lacks exact completed per-test results')
    if {name for name, result in results.items() if result == 'passed'} != passed:
        raise ValueError('execution log passed cases disagree with XML')
    if {name for name, result in results.items() if result == 'skipped'} != skipped:
        raise ValueError('execution log skipped cases disagree with XML')
    tail = lines[end + 1:]
    pass_lines = [re.fullmatch(r'\[  PASSED  \] (\d+) tests?\.', line) for line in tail]
    pass_counts = [int(match[1]) for match in pass_lines if match]
    if pass_counts != [len(passed)]:
        raise ValueError('execution log passed summary disagrees with XML')
    skip_counts, skip_names = [], []
    for line in tail:
        match = re.fullmatch(r'\[  SKIPPED \] (\d+) tests?, listed below:', line)
        name = re.fullmatch(r'\[  SKIPPED \] (\S+)', line)
        if match:
            skip_counts.append(int(match[1]))
        elif name:
            skip_names.append(name[1])
    if (skip_counts != ([len(skipped)] if skipped else [])
            or Counter(skip_names) != Counter(skipped)):
        raise ValueError('execution log skipped summary disagrees with XML')
    excluded = [int(match[1]) for line in tail
                if (match := re.fullmatch(r'\s*YOU HAVE (\d+) DISABLED TESTS?', line))]
    if len(excluded) > 1 or (excluded and excluded[0] == 0):
        raise ValueError('execution log has inconsistent excluded-disabled summaries')
    return excluded[0] if excluded else 0


def validate_xml(path, module, log=None):
    root = ET.parse(path).getroot()
    if root.tag != 'testsuites':
        raise ValueError('expected a gtest testsuites XML root')
    cases = root.findall('./testsuite/testcase')
    if len(cases) != len(root.findall('.//testcase')):
        raise ValueError('unexpected nested testcase XML')
    total = natural(root.get('tests'), 'root tests')
    if total != len(cases):
        raise ValueError('XML root test count disagrees with cases')
    if natural(root.get('failures'), 'root failures') or natural(root.get('errors'), 'root errors'):
        raise ValueError('XML root reports actual failures/errors')
    passed, skipped, disabled, names, translated = set(), set(), set(), set(), set()
    for case in cases:
        name = f"{case.get('classname', '')}.{case.get('name', '')}"
        if not case.get('classname') or not case.get('name') or name in names:
            raise ValueError('missing/duplicate XML testcase identity')
        names.add(name)
        failures, errors = case.findall('failure'), case.findall('error')
        inactive = case.get('status') == 'notrun' or case.get('result') == 'suppressed'
        ordinary_skip = case.find('skipped') is not None or case.get('result') == 'skipped'
        if errors:
            raise ValueError(f'XML testcase error: {name}')
        if failures:
            if (module != 'art_runtime_tests' or log is None or name not in HOST_SKIP_LINES
                    or inactive or ordinary_skip or case.get('status') != 'run'
                    or len(failures) != 1 or failures[0].get('type') != ''
                    or (failures[0].text or '').strip()
                    or not skip_message(name, failures[0].get('message', ''))):
                raise ValueError(f'Uncorroborated XML testcase failure: {name}')
            skipped.add(name)
            translated.add(name)
        elif inactive:
            disabled.add(name)
        elif ordinary_skip:
            skipped.add(name)
        elif case.get('status') == 'run':
            passed.add(name)
        else:
            raise ValueError(f'Unknown XML testcase execution status: {name}')
    if len(root.findall('.//failure')) != len(translated) or root.findall('.//error'):
        raise ValueError('unrecognized failure/error XML outside a testcase')
    if not passed:
        raise ValueError('no passed tests; skipped/disabled tests do not count as passed')
    required = CENSUS_CASES.get(module)
    if required is not None:
        if names != required:
            raise ValueError(f'{module} census testcase inventory mismatch: '
                             f'missing={sorted(required - names)}, extra={sorted(names - required)}')
        if passed != required:
            raise ValueError(f'{module} requires every census testcase to pass: '
                             f'not passed={sorted(required - passed)}')
    if 'disabled' in root.attrib and natural(root.get('disabled'), 'root disabled') != len(disabled):
        raise ValueError('XML disabled count disagrees with cases')
    if 'skipped' in root.attrib and natural(root.get('skipped'), 'root skipped') != len(skipped):
        raise ValueError('XML skipped count disagrees with cases')
    suites = root.findall('./testsuite')
    for suite in suites:
        children = suite.findall('testcase')
        if natural(suite.get('tests'), 'suite tests') != len(children):
            raise ValueError('XML suite test count disagrees with cases')
        known = sum(f"{case.get('classname')}.{case.get('name')}" in translated for case in children)
        if (natural(suite.get('failures'), 'suite failures') != known
                or natural(suite.get('errors'), 'suite errors')):
            raise ValueError('XML suite failure/error count is not the known skip serialization bug')
    excluded_disabled = None
    if log is not None:
        if disabled:
            raise ValueError('isolated execution record cannot silently omit disabled XML cases')
        excluded_disabled = parse_log(log, names, passed, skipped, translated, len(suites), module)
        if required is not None and excluded_disabled:
            raise ValueError(f'{module} census run excludes disabled tests')
    return {'path': str(path), 'passed': len(passed), 'skipped': len(skipped),
            'disabled': len(disabled), 'excluded_disabled': excluded_disabled,
            'corroborated_serialized_skips': len(translated)}


def verify(out_dir, module, fresh_receipt=None, run_record=None):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', module):
        raise ValueError('module must be a simple module name')
    out = Path(out_dir).resolve(strict=True)
    packaging = out / 'host/linux-x86/obj/PACKAGING/art-host-gtest_intermediates'
    if packaging.resolve() != packaging:
        raise ValueError('the gtest packaging directory must not contain symlinks')
    pattern = re.compile(re.escape(module) + r'(?:[0-9]+)?\.xml')
    records = sorted(path for path in packaging.glob(f'{module}*.xml') if pattern.fullmatch(path.name))
    if not records:
        raise ValueError(f'No gtest result XML found for {module}')
    expected = [packaging / f'{module}{bits}.xml' for bits in (32, 64)]
    record = None
    if run_record is not None:
        record = json.loads(regular(Path(run_record)).read_text())
        embedded = Path(record['fresh_receipt']['path'])
        if not embedded.is_absolute() or (fresh_receipt is not None and Path(fresh_receipt).resolve() != embedded.resolve()):
            raise ValueError('run record freshness receipt path mismatch')
        fresh_receipt = embedded
    prepared = None
    if fresh_receipt is not None:
        fresh_receipt = Path(fresh_receipt)
        prepared = load_receipt(fresh_receipt, out, module, packaging, expected)
        if records != expected:
            raise ValueError(f'Expected exact fresh 32/64-bit XML files: {expected}; found {records}')
    logs = load_runs(record, out, module, expected, fresh_receipt, prepared) if record is not None else {}
    summaries = []
    for path in records:
        regular(path)
        if prepared is not None and path.stat().st_mtime_ns < prepared:
            raise ValueError(f'XML predates fresh-run preparation: {path}')
        bits = 32 if path == expected[0] else 64 if path == expected[1] else None
        summaries.append(validate_xml(path, module, logs[bits]['text'] if bits in logs else None))
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out_dir', type=Path)
    parser.add_argument('module')
    parser.add_argument('--fresh-receipt', type=Path)
    parser.add_argument('--run-record', type=Path, help='Hash-bound direct-run record; supplies its freshness receipt')
    args = parser.parse_args()
    for summary in verify(args.out_dir, args.module, args.fresh_receipt, args.run_record):
        excluded = (f", {summary['excluded_disabled']} disabled excluded from XML"
                    if summary['excluded_disabled'] is not None else '')
        print(f"PASS {summary['path']}: {summary['passed']} passed, {summary['skipped']} skipped, "
              f"{summary['disabled']} disabled in XML{excluded} "
              f"({summary['corroborated_serialized_skips']} corroborated isolated-XML skips)")


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ET.ParseError) as error:
        sys.exit(f'Gtest validation failed: {error}')

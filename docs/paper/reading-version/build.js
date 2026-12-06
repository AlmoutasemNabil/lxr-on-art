const fs = require('fs');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, ImageRun, ExternalHyperlink,
  HeadingLevel, AlignmentType, WidthType, ShadingType, BorderStyle, LevelFormat, Footer, PageNumber,
} = require('docx');

const [draftPath, figPath, outPath, benchPath] = process.argv.slice(2);
const bench = JSON.parse(fs.readFileSync(benchPath, 'utf8'));
const br = (w, cand, d) => bench.comparisons.find(x => x.workload === w && x.candidate === cand && x.control === 'stock').paired_median_time_ratio.toFixed(d) + '×';
const draft = fs.readFileSync(draftPath, 'utf8').split('\n');

// ---------- parse the markdown tables out of the supplied draft ----------
const tables = [];
let cur = null;
for (const line of draft) {
  if (line.startsWith('|')) {
    const cells = line.split('|').slice(1, -1).map(c => c.trim());
    if (cells.every(c => /^:?-+:?$/.test(c))) continue;
    if (!cur) { cur = []; tables.push(cur); }
    cur.push(cells);
  } else cur = null;
}
const [tContracts, tControls, tGate, tMain, tBefore, tAfter, tHist, tCapPre, tCapSearch] = tables;
if (tables.length !== 9) throw new Error('expected 9 tables, got ' + tables.length);
const quotes = draft.filter(l => l.startsWith('> ')).map(l => l.slice(2));

// ---------- numbers derived from the main results table ----------
const num = s => parseFloat(String(s).replace(/,/g, ''));
const main = {};
for (const r of tMain.slice(1)) {
  const [w, cap, col, done, wall, gc, pauses, rss] = r;
  main[`${w}|${cap}|${col}`] = { wall: num(wall), rss: num(rss), p50: num(pauses.split('/')[0]) };
}
const ratios = { wall: [], rss: [], p50: [] };
for (const k of Object.keys(main)) {
  if (!k.endsWith('|LXR') || isNaN(main[k].wall)) continue;
  const ms = main[k.replace('|LXR', '|MS')];
  ratios.wall.push(main[k].wall / ms.wall);
  ratios.rss.push(main[k].rss / ms.rss);
  ratios.p50.push(main[k].p50 / ms.p50);
}
const pct = a => [Math.round((Math.min(...a) - 1) * 100), Math.round((Math.max(...a) - 1) * 100)];
const wallPct = pct(ratios.wall), rssPct = pct(ratios.rss);
const p50x = [Math.round(Math.min(...ratios.p50)), Math.round(Math.max(...ratios.p50))];
console.log('derived', { wallPct, rssPct, p50x, n: ratios.wall.length });

// ---------- helpers ----------
const FONT = 'Georgia', SANS = 'Arial';
const W = 9026; // A4 with 1-inch margins
const P = (text, opts = {}) => new Paragraph({
  spacing: { after: 140, line: 300 }, alignment: opts.align,
  children: runs(text, opts),
  ...(opts.indent ? { indent: { left: 500, right: 300 } } : {}),
});
function runs(text, opts = {}) {
  // **bold**, `code`, [[CHECK ...]] highlighted
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\[\[[^\]]+\]\])/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), italics: opts.italics, size: opts.size }));
    const t = m[0];
    if (t.startsWith('**')) out.push(new TextRun({ text: t.slice(2, -2), bold: true, size: opts.size }));
    else if (t.startsWith('`')) out.push(new TextRun({ text: t.slice(1, -1), font: 'Courier New', size: (opts.size || 22) - 2 }));
    else out.push(new TextRun({ text: '[' + t.slice(2, -2) + ']', highlight: 'yellow', size: opts.size }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), italics: opts.italics, size: opts.size }));
  return out;
}
const H1 = t => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const H2 = t => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const B = t => new Paragraph({ numbering: { reference: 'bul', level: 0 }, spacing: { after: 80, line: 290 }, children: runs(t) });
const N = t => new Paragraph({ numbering: { reference: 'num', level: 0 }, spacing: { after: 80, line: 290 }, children: runs(t) });
const Cap = t => new Paragraph({ spacing: { before: 80, after: 220 }, children: runs(t, { size: 19, italics: true }) });
const border = { style: BorderStyle.SINGLE, size: 4, color: 'B8C0C8' };
const borders = { top: border, bottom: border, left: border, right: border };
function T(rows, widths, opts = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  const scale = W / total; const cw = widths.map(w => Math.round(w * scale));
  cw[cw.length - 1] += W - cw.reduce((a, b) => a + b, 0);
  const size = opts.size || 18;
  return new Table({
    width: { size: W, type: WidthType.DXA }, columnWidths: cw,
    rows: rows.map((r, ri) => new TableRow({
      tableHeader: ri === 0, cantSplit: true,
      children: r.map((c, ci) => new TableCell({
        width: { size: cw[ci], type: WidthType.DXA }, borders,
        shading: ri === 0 ? { fill: 'E9EEF3', type: ShadingType.CLEAR, color: 'auto' } : undefined,
        margins: { top: 60, bottom: 60, left: 90, right: 90 },
        children: [new Paragraph({
          alignment: (ci > 0 && !opts.leftAll) ? AlignmentType.RIGHT : AlignmentType.LEFT,
          children: [new TextRun({ text: String(c), bold: ri === 0, font: SANS, size })],
        })],
      })),
    })),
  });
}
const link = (text, url) => new ExternalHyperlink({ link: url, children: [new TextRun({ text, style: 'Hyperlink' })] });
const Ref = (pre, title, url, post) => new Paragraph({
  numbering: { reference: 'refs', level: 0 }, spacing: { after: 90, line: 280 },
  children: [new TextRun({ text: pre, size: 20 }), link(title, url), new TextRun({ text: post, size: 20 })],
});
const r1 = s => num(s).toFixed(1);

// ---------- content ----------
const c = [];
c.push(new Paragraph({ heading: HeadingLevel.TITLE, alignment: AlignmentType.CENTER,
  children: [new TextRun('Counting the Cost: Bringing Reference-Counting Garbage Collection to the Android Runtime')] }));
c.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 40 },
  children: [new TextRun({ text: 'AlmoatasemBellah Mohd Nabil H. Abdallah', size: 24 })] }));
c.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 40 },
  children: [new TextRun({ text: 'Independent researcher · ', size: 21 }), link('almoutasem.com', 'https://almoutasem.com')] }));
c.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 300 },
  children: [new TextRun({ text: '7 December 2026 · doi:10.5281/zenodo.24908099', size: 21, italics: true })] }));

c.push(H1('Abstract'));
c.push(P(`We report what it took to run LXR, a reference-counting garbage collector with concurrent tracing, inside the Android Runtime (ART), and what we measured when it ran. Building on the existing MMTk binding for ART, we connected interpreted and compiled reference stores, native-owned references and weak-reference reads to the collector, then validated the result with fault-injection controls and long randomized stress runs. The stress runs mattered: an unscripted run exposed two collector defects that 48,000 scripted runs had passed. The final build completed 16,765 checked tracing cycles in a two-hour unscripted run with no failures. Performance did not follow. On three small allocation-heavy workloads, our restricted build (non-moving, one collector thread) was ${wallPct[0]}–${wallPct[1]}% slower than ART's mark-sweep collector, used ${rssPct[0]}–${rssPct[1]}% more memory, and had median pauses ${p50x[0]}–${p50x[1]} times longer. A continuation test declared before the final round failed on both of its conditions, and we stopped. We show where the pause time goes, show that one change removed the largest cost, and set out what a fair evaluation would need. The result concerns this restricted port. It is not a general result about LXR or about reference counting.`));

c.push(H1('1. Introduction'));
c.push(P(`A garbage collector that works in one runtime does not automatically work in another. The algorithm sees a graph of managed objects. The runtime also has native metadata that points into the heap, a boot image full of pre-built objects, weak references with their own rules, and compiled code that writes references without going through any interpreter. A port has to get every one of those boundaries right. If it misses one, a live object can be freed. If it is too cautious, it repeats so much work that pauses become long.`));
c.push(P(`LXR is a collector that combines deferred, coalescing reference counting with concurrent tracing for cyclic garbage, on the Immix heap layout [1, 7]. It was evaluated on OpenJDK, where it performed well against that runtime's production collectors. ART, the runtime under Android apps, is a different setting: its collectors are tuned for phones, and there is an existing MMTk binding for it that supports several tracing collectors [3, 4]. We asked a narrow question: can LXR be made to run correctly in ART, and is the resulting prototype promising enough to keep building?`));
c.push(P(`The answer to the first part is yes, within a restricted configuration. The answer to the second is no, on the evidence we collected. This paper reports both.`));
c.push(P('Our contributions are:'));
c.push(N(`**The contracts.** A written account of what the runtime must guarantee to the collector at each boundary: managed stores, compiled array stores, native owners, weak-reference reads and tracing completion (Section 3).`));
c.push(N(`**A correctness method and what it caught.** Fault-injection controls that prove the tests can fail, scripted stress that forces a known dangerous interleaving, and unscripted stress. The unscripted runs found defects the scripted ones missed (Section 4).`));
c.push(N(`**The cost of the store barrier in compiled code**, measured against a direct native-call barrier and against stock ART (Section 5).`));
c.push(N(`**A negative exploratory performance result**, with a breakdown of pause time before and after the main fix, and a diagnosis of why the build needs more memory (Sections 6 to 8).`));
c.push(P(`The collector algorithm is prior work and not a contribution here. We make no claim to be the first to run MMTk collectors on ART, and no claim about whether an LXR-on-ART implementation exists elsewhere (Section 11).`));

c.push(H1('2. Background'));
c.push(P(`**Reference counting with a tracing backup.** LXR keeps a count of references to each object. Counts are not updated on every store. The write barrier records the first overwrite of each reference slot since the last collection, and at the next short pause the collector works out the net change and applies it. Objects whose count reaches zero are freed at that pause. Counting cannot free cycles, so a concurrent trace runs in the background from time to time: an Initial pause starts it, marking runs alongside the application, and a Final pause finishes it and frees unreachable cycles. While marking is active, the same barrier also has to preserve the trace's snapshot of the heap.`));
c.push(P(`**ART and MMTk.** MMTk is a framework of collectors that a runtime connects to through a binding. The ART binding we build on supplies object layout, root scanning and allocation for ART [3]. Our work adds what LXR needs on top: barrier contracts, tracking of native-owned references, reference-processing rules for a collector whose pauses are mostly not tracing pauses, and the compiled-code paths.`));

c.push(H1('3. Design'));
c.push(H2('3.1 Configuration'));
c.push(P(`The build we evaluated runs ordinary RC pauses, concurrent tracing with Initial and Final pauses, and a stop-the-world Full collection as a fallback. It is restricted in four ways, each of which narrows what the results mean:`));
c.push(B(`**Non-moving.** Evacuation is disabled, so objects are never relocated and fragmented space cannot be compacted.`));
c.push(B(`**One collector thread.** Parallel collection work is disabled.`));
c.push(B(`**Eager decrements.** Decrements are applied inside the pause, not lazily in the background.`));
c.push(B(`**A narrow compiled subset.** Compiled code is limited to reference-array stores in selected methods. Everything else runs interpreted.`));
c.push(P(`All work was done on x86_64 Linux in a container. JVMTI class redefinition and managed fork are unsupported. Figure 1 shows the parts and how they connect.`));
c.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 60 },
  children: [new ImageRun({ type: 'png', data: fs.readFileSync(figPath), transformation: { width: 500, height: Math.round(500 * 1179 / 1435) },
    altText: { title: 'Figure 1', description: 'Architecture of the LXR integration in ART', name: 'fig1' } })] }));
c.push(Cap(`Figure 1. The restricted integration. Eligible stores run a prewrite check; the first store to a slot in each epoch records the old target and the slot, which feed RC accounting and, while marking is active, the trace. Weak reads protect their target during marking. Changed native owners are refreshed at RC pauses, and all tracked owners at Initial, Final and Full. The collection policy picks one pause kind at a time; the three are not a fixed sequence. References are processed at Final and Full, and either may clear soft references under memory pressure.`));

c.push(H2('3.2 Barrier and phase contracts'));
c.push(P(`Table 1 lists the contracts the integration relies on and the failure each one prevents. Section 4 describes how they were tested.`));
c.push(T(tContracts, [22, 46, 32], { leftAll: true, size: 17 }));
c.push(Cap('Table 1. Contracts between ART and the collector.'));

c.push(H2('3.3 Compiled stores and the inline barrier'));
c.push(P(`ART's optimizing compiler marks the reference-array stores that survive its existing load/store elimination. Each marked store runs the collector's pre-write step after the Java checks succeed and before the old value is overwritten. Stores that fail a bounds or type check reach their exception path without touching collector state.`));
c.push(P(`The direct way to do this is a native call on every store. The inline variant avoids most of those calls. LXR already keeps one log bit per reference slot, set when the slot has been recorded since the last collection. The generated code checks that the object is in the collector's heap, loads the metadata byte and tests the bit. If the slot is already logged, the store proceeds. If not, the code calls the full barrier, which captures the old value and publishes the logged state atomically. The inline code only reads metadata. Boot-image objects sit outside the heap window and always take the full path.`));

c.push(H2('3.4 Native owners and the remembered set'));
c.push(P(`Some ART objects hold references that live in native memory: classes, dex caches, class loaders and reference objects. The collector has to know when those references change. The first version of the integration re-read every such object at every RC pause, including ordinary objects that had no native references at all. That was correct and very slow (Section 7).`));
c.push(P(`The revised design tracks only objects that can own native references and keeps a set of the ones that have changed since the last pause. An RC pause refreshes only that dirty set and reconciles each owner's references against its previous snapshot. Tracing boundaries still refresh all tracked owners. Entries are removed when an owner dies, before its address can be reused. ART notifies the collector on reference writes, class-related publication, temporary-class retirement and JIT method-type root changes. Boot-image roots are still scanned in full at every pause.`));

c.push(H2('3.5 Reference handling'));
c.push(P(`Soft, weak and phantom references and finalizers are processed only when a tracing cycle finishes or a Full collection runs. During RC-only pauses the referents are kept alive. This is a deliberate limitation: a weak reference can stay uncleared, and its referent retained, until the next tracing cycle. Under memory pressure, reference processing at a Final pause or a Full collection can clear soft references, and a test checks that they are cleared before an out-of-memory error is thrown.`));

c.push(H1('4. Correctness method and findings'));
c.push(P(`We used three kinds of evidence, because each answers a different question.`));
c.push(B(`**Fault-injection controls** ask whether the tests can fail. We break one contract on purpose and require a specific test to detect it.`));
c.push(B(`**Scripted stress** forces one known dangerous interleaving, using a gate that parks the collector at a chosen point, and repeats it under varied timing.`));
c.push(B(`**Unscripted stress** runs several application threads against the collector with no gate, for hours, with a heap consistency check after every tracing cycle.`));

c.push(H2('4.1 Fault-injection controls'));
c.push(P(`The final control suite has 48 expected outcomes across debug and release builds: 26 clean runs and 22 runs with a deliberately omitted obligation. All 48 matched (Table 2). In the compiled-store controls the marking obligation is disabled only while marking is active, and the test detects the premature freeing of an object the application has just made strongly reachable. The weak-reference controls read a weak referent during marking, store it strongly, drop the weak holder and finish the cycle. A separate control replaced the native-owner dirty notification with a no-op, and a stale-child assertion caught it.`));
c.push(T(tControls, [50, 25, 25]));
c.push(Cap('Table 2. Final control outcomes. Every deliberate fault was detected.'));

c.push(H2('4.2 Scripted stress'));
c.push(P(`The scripted campaign ran 48 groups of 1,000 seeded runs each, 48,000 in total: 26 clean groups and 22 with a deliberate omission. There were no collector failures in the clean groups, and every deliberate omission was detected in all 1,000 of its runs. Two runs were flagged by the test harness and traced to mistaken assumptions in the checker. The first assumed a log note from the collector thread always appears before the application observes the state that note describes; one ordering condition was relaxed. The second assumed that four separate Java-side counter reads form an atomic snapshot equal to the collector's final counts; the checker now places each read on the collector's own completion timeline. That second change also tightened the checks on when and where the watched cycle is freed. Both changes are kept in the artifact as patches, with the replay of all 48 controls and the corrupted-evidence cases under each version.`));
c.push(P(`A perfect detection rate also says something about the method. The gate reproduces one schedule very reliably. It shows that the known dangerous moment is handled. It explores nothing else.`));

c.push(H2('4.3 Unscripted stress'));
c.push(P(`The first long unscripted runs used four application threads making random changes to shared arrays and object graphs, reading weak references and dropping objects under allocation pressure, with no gate and no explicit collection requests. After the defects below were fixed, a release build ran for 8 hours and completed 54,141 tracing cycles and 216,571 RC pauses with no failures. A debug build ran for 2 hours and completed 2,939 tracing cycles with no failures. After the later remembered-set change (Section 3.4) the controls were re-run and a further 2-hour release run completed 16,765 tracing cycles and 45,684 RC pauses, again with no failures. Every completed tracing cycle in these runs had a heap consistency check that visited a non-empty set of objects.`));

c.push(H2('4.4 Defects found'));
c.push(P(`The most useful output of the correctness work was the list of things that were wrong. The first unscripted pilot runs failed on a build that had passed the whole scripted campaign.`));
c.push(B(`**Retained referents left with no count.** When a tracing cycle finished, or a Full collection ran, the counts held on behalf of deferred referents were removed. Native reference discovery then skipped referents that were already marked, so a referent that should have stayed alive had nothing holding it. Two debug pilot runs with the same seed showed it in different ways: a freed weak referent reached \`Reference.get\`, and a missing valid-object assertion fired while native references were being refreshed. The fix gives every retained referent a balanced lease for the current collection epoch.`));
c.push(B(`**The same omission for system weak values.** Found by reading the source once the first defect was understood, not by any test. Marked system weak values now receive leases in an extra drain round when tracing closes.`));
c.push(B(`**Stale identity bits in reused space.** About 75 seconds into a later debug pilot, allocation found a valid-object bit already set at the address it was about to use. The RC allocator can reuse newly dead holes inside a block it has reused before, and garbage in those holes that was never promoted still carries its identity bit. The fix clears that metadata for exactly the dead range before the space is overwritten. The original assertion stays in place.`));
c.push(B(`**Consistency checks that checked nothing.** The early heap consistency traversals completed successfully with an empty root set, so they visited no objects. Every earlier "sanity passed" result was void. The traversal was fixed to rescan roots and follow native edges, and all later evidence requires a non-empty traversal.`));
c.push(P(`The 48,000 scripted runs are evidence about the original build only. They were not repeated on the corrected one. The corrected build passed the 48 controls, the soft-reference test and the long unscripted runs of Section 4.3.`));
c.push(P(`The lesson we take from this is practical. Tests that force a known bad interleaving are necessary, because they prove a specific contract is enforced and that the suite can see its violation. They are not sufficient. The first and third defects above lay outside the scripted schedule, and unscripted execution reached them within minutes. And a check that reports success should be made to prove it looked at something.`));

c.push(H1('5. The cost of the store barrier in compiled code'));
c.push(P(`Before normal RC collections were enabled, we measured what the store barrier costs in compiled code. This experiment used an earlier configuration in which the collector ran only Full collections, and no collection occurred inside the timed region. It therefore measures the cost of the barrier and none of the benefit of reference counting.`));
c.push(P(`Two array-store microbenchmarks were used: one with repeated overwrites that the compiler can partly eliminate, and one that carries references between arrays, whose stores all survive. Each of 10 blocks per workload ran four fresh processes: stock mark-sweep, the full native-call barrier without and with load/store elimination, and the inline barrier, 80 processes in all. Table 3 gives the median of the paired per-block ratios against stock.`));
c.push(T([
  ['Workload', 'Full barrier, no elimination', 'Full barrier, with elimination', 'Inline barrier'],
  ['Redundant stores', br('redundant', 'conservative', 1), br('redundant', 'optimized', 1), br('redundant', 'inline', 2)],
  ['Carry', br('carry', 'conservative', 1), br('carry', 'optimized', 1), br('carry', 'inline', 2)],
], [28, 26, 26, 20]));
c.push(Cap('Table 3. Restricted compiled array-store microbenchmarks: median paired elapsed-time ratio relative to stock (1.0 is parity, lower is better). LXR ran in Full-only mode and no collection occurred in the timed region, so these figures measure barrier overhead, not collector throughput.'));
c.push(P(`A native call on every store is ruinous: 38 to 193 times stock. ART's existing store elimination helps only where stores are redundant. The inline log-bit check removes about 95% of the remaining cost. What is left is still 2.3 to 3.6 times stock on these store-only loops, an absolute difference of roughly 2 to 3 nanoseconds per loop step. Reducing that further would mean hoisting the per-store heap and process checks out of loops, which we did not attempt.`));

c.push(H1('6. Exploratory performance'));
c.push(H2('6.1 Setup'));
c.push(P(`Three workloads allocate inside the timed region: object churn, a linked structure with steady turnover, and a bounded cache with eviction. Each keeps about 32,768 live nodes and runs 1,000,000 timed operations after warm-up. All run interpreted. Each collector, workload and heap size was run in 10 fresh processes, 120 in total, and every attempt is retained.`));
c.push(P(`**These workloads are tiny.** The estimated live heap is about 4.1 MiB, and the two heap caps are 2 and 4 times that. At this scale, any fixed cost per pause dominates. That is a property of the experiment, and it shapes every number below.`));
c.push(P(`The environment is a Linux virtual machine under Docker Desktop, limited to two CPUs, with host frequency uncontrolled. The baseline is ART's mark-sweep collector. ART's production collector (CMC) could not run in this environment because the kernel lacks userfaultfd, so there is no comparison with it. The two collectors also account for memory differently: LXR charges its side metadata to the heap cap, and mark-sweep does not. Equal caps therefore do not mean equal usable space.`));

c.push(H2('6.2 The continuation test'));
c.push(P(`A first signal check, before any optimization, showed median pauses near 180 ms and out-of-memory failures at the smaller heap for every workload. We then allowed one bounded round of work with a pass/fail test written down before it started. The test was recorded locally in the artifact, not publicly registered. Its text, verbatim:`));
for (const q of quotes) c.push(P(q, { indent: true, italics: true, size: 20 }));
c.push(P(`Both measured conditions failed (Table 4). Median RC pauses were 38 to 48 ms against a 10 ms target, and the cache workload completed none of its 10 runs at the smaller heap. We stopped optimizing, as the test required.`));
c.push(T(tGate.map((r, i) => i === 0 ? ['Workload', 'Heap', 'Completed', 'RC pauses', 'Median RC pause, ms', 'Per-run range, ms'] : r), [18, 10, 14, 14, 22, 22]));
c.push(Cap('Table 4. The continuation test: RC pauses only, final build.'));

c.push(H2('6.3 Results'));
c.push(T(tMain.map((r, i) => i === 0 ? ['Workload', 'Heap', 'Collector', 'Completed', 'Wall, s', 'GC CPU, %', 'Pause p50 / p99 / max, ms', 'RSS, MiB'] : r), [11, 8, 11, 12, 10, 11, 26, 11], { size: 17 }));
c.push(Cap('Table 5. Final build against mark-sweep (MS). Medians over 10 processes; pauses pooled across all collection kinds. RSS is the process high-water mark including start-up.'));
c.push(P(`In the ${ratios.wall.length} cells where both collectors completed, the restricted LXR build was **${wallPct[0]}–${wallPct[1]}% slower** in wall time, used **${rssPct[0]}–${rssPct[1]}% more memory**, and had **median pauses ${p50x[0]}–${p50x[1]} times longer**. Mark-sweep spent under 1% of CPU in collection; LXR spent 3.5–10%. The cache workload could not run at all at the smaller heap. On no measure, in no cell, did the LXR build do better.`));
c.push(P(`The bounded round did improve the build a great deal relative to where it started (Table 6), but these two rounds were run at different times on a shared host, so the comparison is indicative only.`));
c.push(T(tHist.map((r, i) => i === 0 ? ['Workload, heap', 'Wall before, s', 'Wall after, s', 'GC CPU before, %', 'GC CPU after, %', 'RSS before, MiB', 'RSS after, MiB'] : r), [16, 14, 14, 14, 14, 14, 14], { size: 17 }));
c.push(Cap('Table 6. LXR before and after the bounded round, for the cells that completed in both.'));

c.push(H1('7. Where the pause time goes'));
c.push(P(`To attribute pause time we profiled matched runs with nested timers, before the bounded round (136 RC pauses) and after it (42 RC pauses). Each interval is charged to its innermost scope. The timers add overhead of their own, so these figures show proportions, not exact costs.`));
c.push(T([['Before', 'CPU per RC pause, ms', 'Share, %'], ...tBefore.slice(1).map(r => [r[0], r1(r[1]), r1(r[2])])], [50, 28, 22]));
c.push(Cap('Table 7. Largest contributors to RC pause time before the bounded round.'));
c.push(T([['After', 'CPU per RC pause, ms', 'Share, %'], ...tAfter.slice(1).map(r => [r[0], r1(r[1]), r1(r[2])])], [50, 28, 22]));
c.push(Cap('Table 8. Largest contributors after the remembered set and metadata changes.'));
c.push(P(`Before the change, re-reading native owners cost about 73 ms per pause, 40% of the total, visiting roughly 66,000 owners each time. With the remembered set, that fell to about 0.01 ms, with 40 owner visits across all 42 profiled pauses. This is the clearest result in the study: a cost that looked like part of the collector was an artifact of the integration, and tracking changes removed it.`));
c.push(P(`What remains is led by the boot-image scan, about 26 ms per pause and 60% of the total, unchanged by our work. The same remedy should apply, since boot-image objects change rarely. Below that sit the reference-counting operations themselves: decrements, and increments and promotion for young and old objects, about 16 ms per pause together. Those are the collector doing its job on one thread with the application stopped. Reducing them is what lazy decrements and parallel collection threads are for, and both are disabled here. Even with the boot-image scan removed, this build's pauses would be several times longer than mark-sweep's.`));
c.push(P(`The two changes were applied together and they also changed how often collections happen, so these profiles do not isolate the effect of either one.`));

c.push(H1('8. Memory capacity'));
c.push(P(`The first out-of-memory failures had a simple cause. In the non-moving configuration the collector was still reserving and charging a forwarding-pointer table that only a moving collector needs. In the diagnosed runs that table accounted for 936 to 952 of roughly 1,084 to 1,100 metadata pages (Table 9), nearly doubling the heap charge. We removed it for this configuration only. This is an accounting correction; it does not by itself reduce measured memory by the same amount.`));
c.push(T(tCapPre.map((r, i) => i === 0 ? ['Workload', 'Data pages', 'Metadata pages', 'Unused forwarding pages', 'Available pages'] : r), [22, 18, 20, 24, 16]));
c.push(Cap('Table 9. Heap charge at the point of failure, before the metadata correction.'));
c.push(P(`After the correction, churn and list completed at the smaller heap and the cache workload still did not. At its failure, 7 pages (28 KiB) were available and the allocator needed an 8-page (32 KiB) block. Table 10 gives the smallest cap, in a search at 4 KiB resolution with three seeds, at which each workload completed every run.`));
const mib = s => (num(s) / 1048576).toFixed(2);
c.push(T([
  ['Workload', 'Smallest cap completing 3/3, MiB', 'Multiple of live estimate', 'Next lower cap completed'],
  ...tCapSearch.slice(1).map(r => [r[0], mib(r[1]), num(r[2]).toFixed(2) + '×', r[5]]),
], [20, 30, 26, 24]));
c.push(Cap('Table 10. Smallest tested heap cap at which every seed completed. Empirical brackets, not minima.'));
c.push(P(`Churn and list fit in about 1.2 times the live estimate. The cache needs about 3.6 times. We did not establish why. The live-size counters in these runs were unusable, so we cannot separate fragmentation from retained garbage or from block-granularity effects. A cache with eviction is the kind of workload that leaves scattered holes, and a non-moving collector cannot close them, but that is a hypothesis this study does not test.`));

c.push(H1('9. Limitations'));
c.push(B(`**The configuration is handicapped.** No evacuation, one collector thread, eager decrements, a full boot-image scan at every pause. None of these costs should be attributed to LXR in general.`));
c.push(B(`**The workloads are small, synthetic and interpreted.** They do not represent Android applications, and they say nothing about responsiveness, energy or compiled code at scale.`));
c.push(B(`**The environment is a virtual machine** with two CPUs and no control of host frequency or scheduling.`));
c.push(B(`**There is no production baseline.** The comparison is with mark-sweep only.`));
c.push(B(`**The two parts of the study used different configurations.** The barrier measurements in Section 5 predate normal RC collections.`));
c.push(B(`**Correctness evidence is finite.** Passing controls and stress runs do not prove the absence of races. The measurement build has the diagnostic hooks compiled out, so it was not itself run through the fault-injection controls.`));
c.push(B(`**Reference processing is delayed** to tracing cycles, which can retain weakly reachable objects longer than ART's own collectors would.`));
c.push(B(`**The continuation test was recorded locally,** not registered with a third party.`));
c.push(B(`**The work was AI-assisted** (Section 12) and has not been independently replicated.`));

c.push(H1('10. What a fair evaluation would need'));
c.push(B(`LXR as designed: evacuation, lazy decrements and parallel collection, each validated in ART to the standard of Section 4.`));
c.push(B(`A remembered set for boot-image roots, and barrier coverage for all compiled code: fields, allocation and calls as well as arrays.`));
c.push(B(`Bare-metal Linux and ARM devices, with controlled CPU affinity, frequency and temperature, and ART's production collector as the baseline.`));
c.push(B(`Realistic workloads: established Java suites and Android applications, at several heap sizes, with collection inside the timed region.`));
c.push(B(`Measurements of total time, pause distributions, peak and average memory, and energy, following the methodology of prior ART studies [4, 5].`));
c.push(P(`We did none of this. On the pace of the work reported here, we estimate it at several months.`));

c.push(H1('11. Related work'));
c.push(P(`**LXR and its lineage.** Zhao, Blackburn and McKinley introduced LXR and evaluated it on OpenJDK [1], with a public artifact [2]. Its heap organization comes from Immix [7], and on-the-fly reference counting for Java goes back at least to Levanoni and Petrank [12]. A later experience paper describes adapting LXR for a large production Java service and states that it was not yet in production [6]. Those results concern a different runtime and scale and cannot be transferred to this port.`));
c.push(P(`**MMTk on ART.** The MMTk ART binding [3] is the base for our work. Sareen and Blackburn evaluated MMTk's Immix and SemiSpace collectors against ART's production collectors on Pixel phones, measuring energy [4]. That is the closest published comparison to ours and a far more complete evaluation; it does not involve LXR. Sareen et al. set out a methodology for evaluating memory management on mobile devices [5], which is the standard our measurements do not meet.`));
c.push(P(`**Scope of our search.** We found the existing binding and the evaluations above. We did not find a paper or thesis on LXR in ART. Our search covered indexed public sources and not private or unindexed work, so we make no claim of novelty on that basis.`));

c.push(H1('12. Artifact and AI-use disclosure'));
c.push(P(`The implementation, experiments, data analysis and drafting were AI-assisted under the author's direction. The author is responsible for the claims in this paper. No AI system is an author.`));
c.push(P(`The artifact contains the ART and MMTk source patches against identified upstream commits, the test harness and fixtures, raw results, the failure ledger including every failed attempt, and the recorded continuation test. Numbers in the tables are generated from the saved result files. Build instructions, licence notes and the mapping from each claim to its evidence file are in the artifact's README. The repository is at github.com/AlmoutasemNabil/lxr-on-art, and the archived version is at https://doi.org/10.5281/zenodo.24908099.`));

c.push(H1('References'));
c.push(Ref('W. Zhao, S. M. Blackburn and K. S. McKinley. ', 'Low-Latency, High-Throughput Garbage Collection', 'https://www.steveblackburn.org/pubs/papers/lxr-pldi-2022.pdf', '. PLDI 2022.'));
c.push(Ref('W. Zhao, S. M. Blackburn and K. S. McKinley. ', 'PLDI 2022 Artifact #132: Low-Latency, High-Throughput Garbage Collection', 'https://zenodo.org/records/6501899', '. Zenodo, 2022.'));
c.push(Ref('K. Sareen and contributors. ', 'MMTk ART Binding', 'https://github.com/k-sareen/mmtk-art', '. Source repository.'));
c.push(Ref('K. Sareen and S. M. Blackburn. ', 'Reclaiming Energy: Quantifying the Energy Overheads of Garbage Collection on Mobile Devices', 'https://www.steveblackburn.org/pubs/papers/artenergy-ispass-2026.pdf', '. 2026.'));
c.push(Ref('K. Sareen, S. M. Blackburn, S. S. Hamouda and L. Gidra. ', 'Memory Management on Mobile Devices', 'https://www.steveblackburn.org/pubs/papers/android-ismm-2024.pdf', '. ISMM 2024.'));
c.push(Ref('W. Zhao, S. M. Blackburn, K. S. McKinley, M. Cao and S. S. Hamouda. ', 'Advancing Performance via a Systematic Application of Research and Industrial Best Practice', 'https://www.steveblackburn.org/pubs/papers/prod-oopsla-2025.pdf', '. OOPSLA 2025.'));
c.push(Ref('S. M. Blackburn and K. S. McKinley. ', 'Immix: A Mark-Region Garbage Collector with Space Efficiency, Fast Collection, and Mutator Performance', 'https://www.steveblackburn.org/pubs/papers/immix-pldi-2008.pdf', '. PLDI 2008.'));
c.push(Ref('Android Open Source Project. ', 'Debug ART garbage collection', 'https://source.android.com/docs/core/runtime/gc-debug', '. Documentation.'));
c.push(Ref('Android Open Source Project. ', 'ART runtime/gc/collector_type.h', 'https://android.googlesource.com/platform/art/+/master/runtime/gc/collector_type.h', '. Source file.'));
c.push(Ref('MMTk contributors. ', 'Starting a Port: NoGC', 'https://docs.mmtk.io/portingguide/howto/nogc.html', '. Porting guide.'));
c.push(Ref('MMTk contributors. ', 'MMTk Features and Status', 'https://www.mmtk.io/status', '. Project status page.'));
c.push(Ref('Y. Levanoni and E. Petrank. ', 'An On-the-Fly Reference Counting Garbage Collector for Java', 'https://csaws.cs.technion.ac.il/~erez/Papers/refcount-oopsla.pdf', '. OOPSLA 2001.'));

const doc = new Document({
  creator: 'AlmoatasemBellah Mohd Nabil H. Abdallah',
  title: 'Counting the Cost',
  styles: {
    default: {
      document: { run: { font: FONT, size: 22 } },
      title: { run: { font: SANS, size: 36, bold: true }, paragraph: { spacing: { before: 0, after: 200 }, keepNext: true } },
      heading1: { run: { font: SANS, size: 28, bold: true }, paragraph: { spacing: { before: 320, after: 140 }, keepNext: true } },
      heading2: { run: { font: SANS, size: 23, bold: true }, paragraph: { spacing: { before: 220, after: 110 }, keepNext: true } },
    },
  },
  numbering: { config: [
    { reference: 'bul', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 560, hanging: 280 } } } }] },
    { reference: 'num', levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 560, hanging: 320 } } } }] },
    { reference: 'refs', levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '[%1]', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 560, hanging: 560 } }, run: { size: 20 } } }] },
  ] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], size: 18, font: SANS })] })] }) },
    children: c,
  }],
});
Packer.toBuffer(doc).then(b => { fs.writeFileSync(outPath, b); console.log('wrote', outPath, b.length); });

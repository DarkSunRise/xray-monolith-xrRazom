"""Summarize a local QA run without third-party dependencies."""
import argparse
import csv
import json
import math
import re
import statistics
from pathlib import Path


def require(cond, message):
    if not cond:
        raise ValueError(message)


def lines(path):
    data = path.read_bytes()
    return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig', 'replace').splitlines()


def fields(line):
    return {k: (float(v) if '.' in v else int(v))
            for k, v in re.findall(r'(\w+)=([0-9.]+)', line)}


def pct(values, p):
    return sorted(values)[math.ceil(len(values)*p/100)-1]


def analyze(root):
    run = fields(lines(root/'run.txt')[0])
    bots = run['bots']
    target = run['total']
    require(target == bots, 'Analyze pure load-client runs only. Check mixed observer tests separately.')
    client = lines(root/'client.log')
    server = lines(root/'server.log')
    status = lines(root/'status.txt')
    usage = list(csv.DictReader(lines(root/'usage.csv')))

    def one(name):
        matches = [line for line in client if line.startswith(name+' ')]
        require(len(matches) == 1, 'Expected one '+name+' line')
        return fields(matches[0])

    begin, result, rates = one('HOLD'), one('RESULT'), one('RATES')
    require(result['ready'] == result['worlds'] == bots, 'Missing players or snapshots')
    require(not result['send_failures'] and not result['disconnects'] and not result['failures'], 'Client transport failure')
    require(any(s.startswith('DRAIN ') and 'status=PASS' in s for s in client), 'Disconnect failure')
    require('connected '+str(target) in status and status[-3:] == ['connected 0','saving s3_world','saved s3_world'], 'Missing checkpoint')
    require(not any(re.search('Malformed message|short grant|pool DRY|FATAL ERROR', s) for s in server), 'Server errors')
    require(rates['seconds'] >= run['seconds']-.01 and rates['ai_updates_sec'] > 0, 'Short or inactive test')
    hold, end = begin['ms'], result['ms']
    # Drop the first 2s and final second for timing statistics so that
    # multi-frame batches and process startup skew cannot straddle a transition.
    samples = [fields(s) for s in client if s.startswith('SAMPLE ')]
    stable = [s for s in samples if hold+2000 <= s['ms'] <= end-1000]
    require(len(stable) >= rates['seconds']-5, 'Insufficient client samples')
    require(all(s['ready'] == s['connected'] == bots for s in stable), 'Lost a client')
    min_live = min(s['min_live'] for s in stable)
    require(min_live == bots-1, 'Roster incomplete in the measurement window')
    def rel(t):
        return (int(t)-run['start_ms']) % (2**32)

    # Keep verdicts independent. A send to a closing connection still fails
    # the strict end-to-end check, even when it happens after measurement.
    def wall_ms(s):
        h,m,sec,ms=map(int,re.search(r'\[(\d+):(\d+):(\d+)\.(\d+)\]',s).groups())
        return ((h*60+m)*60+sec)*1000+ms
    first = next(s for s in server if '[s3bench] ms=' in s)
    start_clock = wall_ms(first)-rel(fields(first)['ms'])
    # GNS can notify ClosedByPeer on a different thread before or after a
    # refused send. Match the exact handle in this log only. Keep handles
    # out of aggregate output and preserve failures with no match.
    closed = {}
    for line in server:
        match = re.search(r'on_connection_changed: 3->4 conn=(\d+) inbound=1', line)
        if match:
            closed[match[1]] = wall_ms(line)
    failures = []
    for line in server:
        if 'RELIABLE SEND FAILED' in line:
            time = (wall_ms(line)-start_clock) % 86400000
            kind = re.search(r'RELIABLE SEND FAILED (\w+).*res=(\d+)',line)
            failure = dict(ms_since_result=time-end, message=kind[1], code=int(kind[2]))
            handle = re.search(r'conn=(\d+)', line)
            if handle and handle[1] in closed:
                dt = wall_ms(line)-closed[handle[1]]
                failure['ms_since_same_peer_close'] = (dt+43200000) % 86400000-43200000
            failures.append(failure)
    intervals, work, free, ramp = [], [], [], []
    batches = 0
    for s in server:
        if '[s3bench] ms=' not in s:
            continue
        header, data = s.split(' samples ')
        h = fields(header)
        stamp = rel(h['ms'])
        pairs = [tuple(map(int, sample.split('/'))) for sample in data.split()]
        ms = sum(a for a, _ in pairs)/1000
        # A batch ends at stamp. Rewind through its individual intervals,
        # excluding the first 150ms (the wake from the 10 Hz idle loop).
        cursor = stamp
        for interval, _ in reversed(pairs):
            if 150 <= cursor <= hold:
                ramp.append(interval)
            cursor -= interval/1000
        if stamp-ms < hold+2000 or stamp > end-1000:
            continue
        require(h['peers'] == h['ready'] == h['alive'] == target, 'Server roster incomplete')
        batches += 1
        free.append(h['ids'])
        intervals.extend(a/1000 for a, _ in pairs)
        work.extend(b/1000 for _, b in pairs)
    require(sum(intervals)/1000 > rates['seconds']-7, 'Incomplete host timing')
    measure = [r for r in usage if hold+2000 <= rel(r['ms']) <= end-1000]
    require(len(measure)>1,'No CPU measurements')
    def delta(k):
        return int(measure[-1][k])-int(measure[0][k])
    duration = rel(measure[-1]['ms'])-rel(measure[0]['ms'])
    counters = [int(x) for line in server for x in re.findall(r'\((\d+) deferred\)',line)]
    require(counters,'No RPC stats')
    snapshots = [tuple(map(int, match.groups())) for line in server
                 if (match := re.search(r'raw (\d+) B -> rtc (\d+) B .*serialize (\d+) ms .*compress (\d+) ms', line))]
    require(len(snapshots)==bots,'Expected one snapshot per client')
    raw, packed, serialize, compress = zip(*snapshots)
    skipped = result['gaps']-begin['gaps']
    delivered = result['player_rx']-begin['player_rx']
    require(delivered>0, 'No state delivered')
    return dict(players=target, hold_s=rates['seconds'], stagger_ms=run['stagger'],
                strict_status='FAIL' if failures else 'PASS', server_send_failures=failures,
                ramp_s=round(hold/1000,2), slowest_join_ms=result['max_join_ms'],
                ramp_max_ms=round(max(ramp,default=0)/1000,2),
                join_serialization_ms=round(statistics.mean(serialize),2),
                join_compression_ms=round(statistics.mean(compress),2),
                join_raw_bytes=sum(raw), join_packed_bytes=sum(packed),
                server_samples=batches, measured_frames=len(work), min_seen=min_live,
                ticks_s=round(1000/statistics.mean(intervals),2),
                tick_p50_ms=round(pct(intervals,50),2), tick_p99_ms=round(pct(intervals,99),2),
                tick_max_ms=round(max(intervals),2), ticks_over_50_ms=sum(x>50 for x in intervals),
                mean_work_ms=round(statistics.mean(work),2), work_p99_ms=round(pct(work,99),2),
                cpu_cores=round(delta('cpu_ms')/duration,2),
                driver_cores=round(delta('driver_ms')/duration,2),
                private_gib=round(max(int(r['private_bytes']) for r in measure)/2**30,3),
                working_gib=round(max(int(r['working_bytes']) for r in measure)/2**30,3),
                id_min=min(free), host_payload_mbps=round(8*rates['rx_bytes_sec']/1e6,3),
                client_payload_mbps=round(8*rates['tx_bytes_sec']/1e6,3),
                pose_in_s=rates['player_tx_sec'], pose_out_s=rates['player_rx_sec'],
                ai_updates_s=rates['ai_updates_sec'], seq_gaps=skipped,
                seq_gap_pct=round(100*skipped/(delivered+skipped),4),
                send_skips=result['skips']-begin['skips'], deferred_frames_log=sum(counters),
                disconnects=result['disconnects'], send_failures=result['send_failures'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('paths', nargs='+', type=Path)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    reports = [analyze(path) for path in args.paths]
    out = json.dumps(reports, indent=2)
    if args.json:
        args.json.write_text(out+'\n', encoding='utf-8')
    print(out)
    if any(row['strict_status']!='PASS' for row in reports):
        raise SystemExit('Strict check failed. See server_send_failures, timing relative to RESULT in ms.')

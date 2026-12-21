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


def coverage(stamps, start, end, gap, label):
    """Bound gaps at both edges and inside a sampled window."""
    require(stamps and start <= stamps[0] and stamps[-1] <= end, 'Missing '+label)
    require(all(a < b for a, b in zip(stamps, stamps[1:])), 'Out-of-order '+label)
    edges = [start, *stamps, end]
    require(all(b-a <= gap for a, b in zip(edges, edges[1:])), 'Gap in '+label)


def phase_stats(cpu, batches):
    # Match the entire set of per-batch frame counts and work, not just their sums.
    # Main and Wait are disjoint. The other phase timers can overlap.
    valid = [s for s in cpu if s['ms'] in batches]
    require(valid and [s['ms'] for s in valid] == list(batches), 'Incomplete phase measurements')
    for s in valid:
        count, total = batches[s['ms']]
        require(s['frames'] == count and abs(s['work_us'] - total/count) <= 0.51,
                'Phase window does not match server ticks')
        require(s['main_us'] + s['wait_us'] <= s['work_us'] + 3, 'Overlapping main/wait timers')
        require(s.keys() == valid[0].keys(), 'Missing phase counters')
    frames = sum(s['frames'] for s in valid)
    return {k: round(sum(s[k]*s['frames'] for s in valid)/frames, 2)
            for k in valid[0] if k not in ('ms','frames') and '_max' not in k}


def lighting_stats(server, rel, hold, end, players):
    # Each row samples all players at one instant and times the last ~3 s.
    # Skip any timing window that includes the join ramp.
    rows = [fields(line) for line in server if '[s3light]' in line]
    rows = [r for r in rows if hold+3500 <= rel(r['ms']) <= end-1000]
    coverage([rel(r['ms']) for r in rows], hold+3500, end-1000, 4500, 'lighting')
    for r in rows:
        require(r['alive'] == r['sampled'] == players and r['frames'] > 0,
                'Missing lighting samples for connected players')
        require(0 <= r['min_l'] <= r['max_l'] and 0 <= r['avg_us'] <= r['max_us'],
                'Invalid lighting counters')
    total = sum(r['frames'] for r in rows)
    return dict(samples=len(rows), frames=total, players=players,
                min_l=min(r['min_l'] for r in rows), max_l=max(r['max_l'] for r in rows),
                avg_us=round(sum(r['avg_us']*r['frames'] for r in rows)/total, 2),
                max_us=max(r['max_us'] for r in rows))


def analyze(root):
    manifest = lines(root/'run.txt')[0]
    run = fields(manifest)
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

    config = one('START')
    destinations = [line.split(' DEST level=', 1)[1] for line in client if ' DEST level=' in line]
    if destinations:
        require(len(destinations) == target and len(set(destinations)) == 1 and
                destinations[0] in ('l01_escape', 'l05_bar'), 'Unexpected level or missing destination')
    require(config['players'] == config['total'] == bots and not config['observers'] and
            config['seconds'] == run['seconds'] and config['stagger_ms'] == run['stagger'] and
            config['drain_ms'] == run['drain'], 'Run/client settings disagree')
    begin, result, rates = one('HOLD'), one('RESULT'), one('RATES')
    require(begin['ready'] == begin['worlds'] == result['ready'] == result['worlds'] == bots,
            'Missing players or snapshots')
    require(not result['send_failures'] and not result['disconnects'] and not result['failures'], 'Client transport failure')
    require(any(s.startswith('DRAIN ') and 'status=PASS' in s.split() for s in client), 'Disconnect failure')
    require('connected '+str(target) in status and status[-3:] == ['connected 0','saving s3_world','saved s3_world'], 'Missing checkpoint')
    require(not any(re.search('Malformed message|short grant|pool DRY|FATAL ERROR', s) for s in server), 'Server errors')
    require(rates['seconds'] >= run['seconds']-.01 and rates['ai_updates_sec'] > 0, 'Short or inactive test')
    hold, end = begin['ms'], result['ms']
    elapsed = (end-hold)/1000
    require(elapsed >= run['seconds'] and abs(elapsed - rates['seconds']) < .006,
            'HOLD duration disagrees with RESULT')
    for name in ('rx_bytes', 'tx_bytes', 'player_tx', 'player_rx', 'ai_updates', 'near_rx', 'far_rx'):
        if name in result:
            require(abs((result[name]-begin[name])/elapsed - rates[name+'_sec']) < .006,
                    'Rate disagrees with HOLD counters for '+name)
    # Drop the first 2s and final second for timing statistics so that
    # multi-frame batches and process startup skew cannot straddle a transition.
    samples = [fields(s) for s in client if s.startswith('SAMPLE ')]
    stable = [s for s in samples if hold+2000 <= s['ms'] <= end-1000]
    coverage([s['ms'] for s in stable], hold+2000, end-1000, 1750, 'client samples')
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
    first = next((s for s in server if '[s3bench] ms=' in s), None)
    require(first, 'Missing host timing')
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
    batches = {}
    previous = None
    for s in server:
        if '[s3bench] ms=' not in s:
            continue
        header, data = s.split(' samples ')
        h = fields(header)
        stamp = rel(h['ms'])
        pairs = [tuple(map(int, sample.split('/'))) for sample in data.split()]
        require(pairs and all(a > 0 for a, _ in pairs), 'Empty or invalid frame batch')
        ms = sum(a for a, _ in pairs)/1000
        # A period is start-to-start. The host timestamps the batch AFTER
        # the last frame's work, which can run for hundreds of milliseconds.
        last_start = stamp - pairs[-1][1]/1000
        cursor = last_start
        for interval, _ in reversed(pairs):
            if 150 <= cursor <= hold:
                ramp.append(interval)
            cursor -= interval/1000
        if last_start-ms < hold+2000 or stamp > end-1000:
            continue
        require(h['peers'] == h['ready'] == h['alive'] == target, 'Server roster incomplete')
        if previous is None:
            require(last_start-ms <= hold+3500, 'Missing start of host timing')
        else:
            # GetTickCount has coarser resolution than the interval timer.
            require(abs(last_start-ms-previous) <= 100, 'Gap or overlap in host timing')
        previous = last_start
        require(h['ms'] not in batches, 'Duplicate host timestamp')
        batches[h['ms']] = (len(pairs), sum(b for _, b in pairs))
        free.append(h['ids'])
        intervals.extend(a/1000 for a, _ in pairs)
        work.extend(b/1000 for _, b in pairs)
    require(previous is not None and previous >= end-2500 and sum(intervals)/1000 > elapsed-7,
            'Incomplete host timing')
    measure = [r for r in usage if hold+2000 <= rel(r['ms']) <= end-1000]
    coverage([rel(r['ms']) for r in measure], hold+2000, end-1000, 950, 'process samples')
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
    require(skipped >= 0 and (delivered > 0 if bots > 1 else delivered == skipped == 0),
            'Unexpected number of remote states')
    out = dict(players=target, hold_s=rates['seconds'], stagger_ms=run['stagger'],
                short_prediction=bool(run['short_prediction']) if 'short_prediction' in run else None,
                measured_s=round(sum(intervals)/1000, 3), phase_data=False, per_peer_ai_data=False,
                strict_status='FAIL' if failures else 'PASS', server_send_failures=failures,
                ramp_s=round(hold/1000,2), slowest_join_ms=result['max_join_ms'],
                ramp_max_ms=round(max(ramp,default=0)/1000,2),
                join_serialization_ms=round(statistics.mean(serialize),2),
                join_compression_ms=round(statistics.mean(compress),2),
                join_raw_bytes=sum(raw), join_packed_bytes=sum(packed),
                server_samples=len(batches), measured_frames=len(work), min_seen=min_live,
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
                seq_gap_pct=round(100*skipped/(delivered+skipped),4) if delivered else None,
                send_skips=result['skips']-begin['skips'], deferred_frames_log=sum(counters),
                disconnects=result['disconnects'], send_failures=result['send_failures'])
    if 'min_live_bots' in result or 'scenario=' in manifest or 'capacity' in config:
        info = next(line for line in client if line.startswith('START '))
        scenario = re.search(r'\bscenario=(\w+)', info)
        require(scenario and scenario[1] in ('idle','loose','move','spread','split','patrol','cross') and
                ('scenario='+scenario[1]) in manifest.split(), 'Scenario mismatch')
        require(all(config.get(k, 0) == run[k] for k in
                    ('tags','shots','abrupt','refill','refill_burst','cohort') if k in run),
                'Event settings disagree')
        extra = scale_stats(target, scenario[1], config, stable, result,
                            one('DRAIN'), rates, server, rel, hold, end)
        out.update(extra)
        if 'all_poses' in run:
            require(out['all_poses'] == bool(run['all_poses']), 'Unexpected routing mode')
        if 'peers_with_ai' in rates or 'refill' in config:
            require(rates.get('peers_with_ai') == target and rates['ai_min'] > 0,
                    'Missing per-client AI updates')
            out.update(per_peer_ai_data=True, peers_with_ai=rates['peers_with_ai'],
                       ai_min=rates['ai_min'], ai_max=rates['ai_max'])
        if 'refill' in config or 'lease_conflicts' in result:
            require(result['lease_conflicts'] == 0, 'Duplicate object IDs')
            expected = config['refill'] * target
            require(not expected or config['refill_wanted'] == config['lease'] - config['lease']//2 + 1,
                    'Refill request does not match the lease threshold')
            require(result['refill_tx'] == result['refill_rx'] == result['refill_ok'] == expected,
                    'Incomplete ID lease refill')
            require(result['refill_ids'] == expected * config['refill_wanted'] and
                    result['lease_unique'] == target * config['lease'] + result['refill_ids'],
                    'Missing object IDs')
            out.update(refill=bool(config['refill']), refill_ok=result['refill_ok'],
                       refill_ids=result['refill_ids'], lease_unique=result['lease_unique'])
            if 'refill_burst' in config:
                out.update(refill_burst=bool(config['refill_burst']), cohort=config['cohort'])
        # The earliest load clients predate both refill tests and phase timers.
        cpu = [fields(line) for line in server if '[s3cpu]' in line]
        require(cpu or 'refill' not in config, 'Missing phase measurements')
        if cpu:
            out.update(phase_data=True, phases=phase_stats(cpu, batches))
        if run.get('lighting'):
            out['lighting'] = lighting_stats(server, rel, hold, end, target)
        else:
            require(not any('[s3light]' in s for s in server), 'Unlabelled lighting run')
    if destinations:
        out['level'] = destinations[0]
        require(out['level'] == 'l01_escape' or out['scenario'] == 'idle', 'Unexpected Bar layout')
    return out


def routing_window(server, rel, hold, end):
    # Counts refer to (ms - period, ms]. Check failures on every interval
    # intersecting HOLD, even when it straddles the warm-up or drain boundary.
    # For rates, use only full intervals inside the trimmed window.
    active, stable = [], []
    for line in server:
        if '[s3aoi]' not in line:
            continue
        row = fields(line)
        stop = rel(row['ms'])
        start = stop - row['period']
        if stop < hold or start >= end:
            continue
        require(row['period'] > 0 and not row['failed'], 'Invalid period or failed pose send during HOLD')
        require(start == active[-1] if active else start <= hold, 'Gap or overlap in routing counters')
        active.append(stop)
        if hold+2000 <= start and stop <= end-1000:
            stable.append(row)
    require(stable, 'No complete routing counters')
    coverage([t for t in active if t <= end], hold, end, 2000, 'routing counters')
    require(len({p['all'] for p in stable}) == 1, 'Routing mode changed mid-test')
    return stable


def population_rows(p, line, n):
    rows = [list(map(int, row.split('/'))) for row in line.partition(' clusters ')[2].split()]
    require(p['alive'] == n and len(rows) == p['groups'] and p['link'] == 80 and
            all(len(r) == 4 and r[0] > 0 and r[3] <= r[1] <= p['npc'] and r[2] <= p['alife']
                for r in rows) and sum(r[0] for r in rows) == n, 'Incomplete population probe')
    require(sum(r[1] > 0 for r in rows) == p['populated'] and
            sum(r[3] > 0 for r in rows) == p['distinct'] and sum(r[3] for r in rows) <= p['npc'],
            'Inconsistent NPC counts')
    return rows


def scale_stats(n, scenario, config, stable, result, drain, rates, server, rel, hold, end):
    """Verify group membership independently on the host and the receiving clients."""
    require(drain['closed'] == n and not drain['disconnects'], 'Incomplete departure')
    if not config['abrupt']:
        require(drain['acked'] == n, 'Goodbye was not acknowledged')
        require(sum('(graceful exit)' in line for line in server) == n, 'Unconfirmed host departure')
    require(not result['event_errors'], 'Invalid event sequence')
    for event, enabled in [('tag', config['tags']), ('remove', config['tags']), ('shot', config['shots'])]:
        if enabled:
            sent, received = result[event + '_tx'], result[event + '_rx']
            require(sent and received == sent * (n - 1), 'Incomplete relay of '+event)
    require(result['tag_tx'] == result['remove_tx'], 'Unremoved tags')
    require(all(s['min_live_bots'] == n-1 for s in stable), 'Missing live bot')

    probes = [(p, line) for line in server if '[s3pop]' in line
              and hold+2000 <= rel((p := fields(line))['ms']) <= end-1000]
    coverage([rel(p['ms']) for p, _ in probes], hold+2000, end-1000, 4500, 'population probes')
    observations = [population_rows(p, line, n) for p, line in probes]
    group_counts = [p['groups'] for p, _ in probes]
    groups = min(n, {'spread':4, 'cross':4, 'split':2, 'patrol':2}.get(scenario, 1))
    per_group, remainder = divmod(n, groups)
    cluster_sizes = [per_group] * (groups - remainder) + [per_group + 1] * remainder
    near_pairs = sum(c*(c-1) for c in cluster_sizes)
    far_pairs = n*(n-1) - near_pairs
    if scenario != 'cross':
        require(all(p['groups'] == groups for p, _ in probes), 'Unexpected host grouping')
        for (p, _), rows in zip(probes, observations):
            require(sorted(r[0] for r in rows) == cluster_sizes, 'Uneven spatial distribution')
            # 80 m routing groups may share A-Life. Split and patrol use two
            # compact pads over 1 km apart and requires exclusive local NPCs.
            if scenario in ('split','patrol') and n > 1:
                require(p['diameter'] > max(1000, 2*p['radius'] + 2*p['link']) and
                        p['distinct'] == 2 and all(r[2] > 0 for r in rows),
                        'Split lacks two distant groups with exclusive NPCs and online A-Life')
        require(all(s['near_live'] == near_pairs and s['far_live'] == far_pairs and
                    s['min_near_live'] == min(cluster_sizes)-1 and s['min_far_live'] == n-max(cluster_sizes)
                    for s in stable),
                'Receiving clients disagree on near/far membership')
    else:
        movers = sum(i//4 % 8 == 0 for i in range(n))
        require(result['crossed'] == movers and group_counts[-1] == groups and
                (n == 1 or min(group_counts) < groups), 'Host did not observe the expected crossing')
    if scenario == 'patrol':
        diameters = [p['diameter'] for p, _ in probes]
        require(n > 1 and max(diameters) - min(diameters) >= 2.5,
                'Distant player motion missing from server-side measurements')
    routing = routing_window(server, rel, hold, end)
    if n > 1:
        # relay_player_state emits one decision for every other ready peer,
        # including destinations whose update was intentionally omitted.
        for row in routing:
            incoming, remainder = divmod(row['near'] + row['far'] + row['omitted'], n-1)
            require(incoming and not remainder, 'Incomplete routing fan-out')
            if scenario != 'cross':
                require((min(cluster_sizes)-1)*incoming <= row['near'] <= (max(cluster_sizes)-1)*incoming,
                        'Host routing disagrees with group sizes')
    for key, pairs in [('near', near_pairs), ('far', far_pairs)]:
        if pairs or (scenario == 'cross' and n > 1):
            require(rates[key+'_rx_sec'] > 0 and sum(p[key] for p in routing) > 0,
                    'No '+key+' pose traffic')
    if routing[0]['all']:
        require(not sum(p['omitted'] for p in routing), 'Unexpected throttling')
    elif scenario in ('spread','split','patrol','cross') and far_pairs:
        require(sum(p['omitted'] for p in routing) > 0, 'No distance filtering')
    cut = [fields(line) for line in server if '[s3server] world cut ' in line]
    require(len(cut) == n, 'Missing world cut timings')
    def bounds(name):
        values = [p[name] for p, _ in probes]
        return [min(values),max(values)]
    admissions = [fields(line) for line in server if '[s3server] admission players=' in line]
    require(len(admissions) == n, 'Missing admission results')
    return dict(scenario=scenario, slots=config['capacity'], lease=config['lease'], acked=drain['acked'],
                min_admission_margin=min(r['available_ids'] - r['required_ids'] for r in admissions),
                abrupt=bool(config['abrupt']), all_poses=bool(routing[0]['all']),
                cut_mean_ms=round(statistics.mean(c['build_ms'] for c in cut),2),
                cut_max_ms=max(c['build_ms'] for c in cut), probe_count=len(probes),
                routing_s=sum(p['period'] for p in routing)/1000,
                groups=bounds('groups'), diameter_m=bounds('diameter'), radius_m=bounds('radius'),
                live_npc=bounds('npc'), online_alife=bounds('alife'), groups_with_npc=bounds('populated'),
                groups_with_exclusive_npc=bounds('distinct'), probe_us=bounds('probe_us'),
                near_pose_s=rates['near_rx_sec'], far_pose_s=rates['far_rx_sec'],
                near_hz=round(rates['near_rx_sec']/near_pairs,2) if near_pairs and scenario!='cross' else None,
                far_hz=round(rates['far_rx_sec']/far_pairs,2) if far_pairs and scenario!='cross' else None,
                omitted_s=round(1000*sum(p['omitted'] for p in routing)/sum(p['period'] for p in routing),2),
                tag_sent=result['tag_tx'], tag_received=result['tag_rx'], remove_received=result['remove_rx'],
                shot_sent=result['shot_tx'], shot_received=result['shot_rx'], crossed=result['crossed'])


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

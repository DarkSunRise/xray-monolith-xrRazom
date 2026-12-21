"""Synthetic load telemetry. Run with python -B test_analyze.py."""
import unittest

if __package__:
    from . import analyze
else:
    import analyze


def routing(full=False, n=4):
    near = sum(len(range(i, n, 2)) * (len(range(i, n, 2))-1) for i in range(2))
    far = n*(n-1)-near
    return [f'[s3aoi] ms={ms} period=1000 failed=0 all={int(full)} near={4*near} '
            f'far={4*far if full else far} omitted={0 if full else 3*far}' for ms in range(1000, 41001, 1000)]


def groups(n=4, scenario='split', full=False, diameter=1070, exclusive=1, bad_min=False, crossed=0):
    # Small synthetic groups exercise the checker without any local session data.
    config = dict(capacity=100, lease=128, abrupt=0, tags=0, shots=0)
    drain = dict(closed=n, acked=n, disconnects=0)
    result = dict(event_errors=0, tag_tx=0, remove_tx=0, tag_rx=0, remove_rx=0,
                  shot_tx=0, shot_rx=0, crossed=crossed)
    sizes = [len(range(i, n, 2)) for i in range(min(n, 2))]
    near = sum(s*(s-1) for s in sizes)
    far = n*(n-1)-near
    stable = [dict(min_live_bots=n-1, near_live=near, far_live=far,
                   min_near_live=0 if bad_min else min(sizes)-1, min_far_live=n-max(sizes))]
    rates = dict(near_rx_sec=near, far_rx_sec=far)
    server = routing(full, n)
    server += ['(graceful exit)', '[s3server] world cut build_ms=1',
               '[s3server] admission players=1 available_ids=1000 required_ids=500'] * n
    for ms in range(4000, 40001, 3000):
        pads = sizes
        if scenario == 'cross':
            pads = [n] if 14000 < ms < 26000 else [1]*n
        rows = ' '.join(f'{size}/1/3/{exclusive}' for size in pads)
        distance = diameter(ms) if callable(diameter) else diameter
        server.append(f'[s3pop] ms={ms} alive={n} groups={len(pads)} diameter={distance} '
                      f'link=80 radius=405 npc={n} alife=20 populated={len(pads)} '
                      f'distinct={len(pads)*exclusive} probe_us=20 clusters {rows}')
    return analyze.scale_stats(n, scenario, config, stable, result, drain, rates, server, int, 1000, 41000)


class AnalysisTests(unittest.TestCase):
    def test_lighting_requires_every_avatar(self):
        rows = [f"[s3light] ms={ms} alive=100 sampled=100 frames=120 avg_us=95.7 "
                f"max_us=140 min_l=0.25 max_l=0.66" for ms in range(3000, 28000, 3000)]
        stats = analyze.lighting_stats(rows, int, 0, 30000, 100)
        self.assertEqual((stats['samples'], stats['avg_us']), (8, 95.7))
        for bad in (rows[:4]+rows[5:], [r.replace('sampled=100', 'sampled=99') for r in rows]):
            with self.assertRaises(ValueError):
                analyze.lighting_stats(bad, int, 0, 30000, 100)

    def test_batch_alignment(self):
        batches = {1000: (2, 20), 2000: (3, 60)}
        first = dict(ms=1000, frames=2, work_us=10, main_us=6, wait_us=2)
        last = dict(ms=2000, frames=3, work_us=20, main_us=12, wait_us=7)
        self.assertEqual(analyze.phase_stats([first, last], batches)['work_us'], 16)
        for rows in ([first], [first, first], [last, first],
                     [dict(first, frames=3), dict(last, frames=2)], [first, dict(last, work_us=25)]):
            with self.assertRaises(ValueError):
                analyze.phase_stats(rows, batches)

    def test_missing_coverage(self):
        for times in ([], [7000, 10000], [3000, 9000], [3000, 6000]):
            with self.assertRaises(ValueError):
                analyze.coverage(times, 0, 12000, 4500, 'population')

    def test_routing_includes_hold_edges(self):
        rows = routing()
        self.assertEqual(len(analyze.routing_window(rows, int, 1500, 40500)), 35)
        for bad in (rows[:8], rows[:8]+rows[9:], rows[:1]+[rows[1].replace('failed=0', 'failed=1')]+rows[2:],
                    rows[:-1]+[rows[-1].replace('failed=0', 'failed=1')]):
            with self.assertRaises(ValueError):
                analyze.routing_window(bad, int, 1500, 40500)

    def test_split_requires_separate_population(self):
        for n in (1, 2, 3, 4, 99, 100):
            self.assertTrue(groups(n=n, full=True)['all_poses'])
        for change in (dict(exclusive=0), dict(diameter=140), dict(bad_min=True)):
            with self.assertRaises(ValueError):
                groups(**change)

    def test_cross_requires_expected_movers(self):
        self.assertEqual(groups(scenario='cross', crossed=4)['groups'], [1, 4])
        with self.assertRaises(ValueError):
            groups(scenario='cross', crossed=1)

    def test_patrol_requires_motion_on_server(self):
        observed = groups(scenario='patrol', diameter=lambda ms: 1070 + 3*(ms % 2_000 == 0))
        self.assertEqual(observed['diameter_m'], [1070, 1073])
        with self.assertRaises(ValueError):
            groups(scenario='patrol')


if __name__ == '__main__':
    unittest.main()

"""Controlled H1-H9 ICMP comparison. Execute inside the running Mininet CLI.
Requires the previously validated ONOS routing and network monitor modules.
"""
import os
import csv
import re
import signal
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

PROJECT = Path(os.environ.get("SDN_PROJECT_DIR", str(Path.cwd()))).resolve()
DELAY_AT = 10.0
FAILURE_AT = 45.0
END_AT = 70.0
RTT_THRESHOLD = 10.097
UTIL_THRESHOLD = 80.0
REQUIRED_SAMPLES = 3
PRIMARY = 'S2-S1'
ALTERNATIVE = ('S2-S3', 'S3-S4', 'S4-S1')


def rtt_window(path, start, end):
    values = [float(rtt) for ts, rtt in re.findall(
        r'\[(\d+\.\d+)\].*?bytes from.*?time=([\d.]+)',
        path.read_text(errors='replace')) if start <= float(ts) < end]
    return statistics.mean(values) if values else None


def run(net, mode):
    if mode not in ('reactive', 'preventive'):
        raise ValueError('mode must be reactive or preventive')
    sys.path.insert(0, str(PROJECT))
    import module_routing_onos as routing
    import module_network_monitor as monitoring

    # Explicitly set capacities for this delay/failure experiment.
    monitoring.CAPACITY.update({name: 100_000_000 for name in monitoring.LINKS})
    monitor = monitoring.NetworkMonitor('')
    monitor.auth = routing.auth
    h1, h9 = net.get('h1'), net.get('h9')
    folder = PROJECT / 'results' / 'rerouting' / (
        'comparison_' + mode + '_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    folder.mkdir(parents=True, exist_ok=False)
    pingfile = folder / 'ping.txt'
    stop = threading.Event()
    lock = threading.Lock()
    errors = []
    processes = []
    handles = []
    worker = None
    delay_added = False
    failure_attempted = False
    switched = False
    origin = None
    eventfile = open(folder / 'events.txt', 'w', buffering=1)

    def event(msg):
        with lock:
            now = time.time()
            elapsed = time.monotonic() - origin if origin is not None else 0.0
            line = f'{now:.6f} | {elapsed:.3f}s | {msg}'
            print(line, flush=True)
            eventfile.write(line + '\n')

    def active_links():
        active = set()
        for link in routing.api('GET', '/links')['links']:
            if link.get('state') != 'ACTIVE':
                continue
            def endpoint(p):
                return (int(p['device'].split(':')[-1], 16), int(p['port']))
            active.add((endpoint(link['src']), endpoint(link['dst'])))
        return active

    def available(name, links):
        a, b = monitoring.LINKS[name]
        return (a, b) in links and (b, a) in links

    def start_process(args, name, host=None):
        log = open(folder / name, 'w')
        handles.append(log)
        launch = host.popen if host is not None else subprocess.Popen
        p = launch(args, stdout=log, stderr=subprocess.STDOUT)
        processes.append(p)
        return p

    def wait_until(offset):
        return not stop.wait(max(0.0, origin + offset - time.monotonic()))

    def impairments():
        nonlocal delay_added, failure_attempted
        try:
            if not wait_until(DELAY_AT):
                return
            subprocess.check_call(['tc', 'qdisc', 'add', 'dev', 's2-eth1',
                                   'parent', '5:1', 'handle', '10:', 'netem',
                                   'delay', '25ms'])
            delay_added = True
            event('DELAY_25MS_APPLIED')
            if not wait_until(FAILURE_AT):
                return
            failure_attempted = True
            event('LINK_DOWN_REQUESTED')
            net.configLinkStatus('s1', 's2', 'down')
            event('LINK_DOWN_COMPLETED')
        except Exception as exc:
            errors.append(str(exc))
            event('IMPAIRMENT_ERROR: ' + str(exc))
            stop.set()

    try:
        event('TEST_INITIALIZED mode=' + mode)
        for sw in ('s1', 's2'):
            flows = subprocess.check_output(
                ['ovs-ofctl', '-O', 'OpenFlow13', 'dump-flows', sw], text=True)
            if 'priority=45001' in flows or 'priority=45000' not in flows:
                raise RuntimeError('Reset to primary path before testing')
        qdisc = subprocess.check_output(['tc', 'qdisc', 'show', 'dev', 's2-eth1'], text=True)
        classes = subprocess.check_output(['tc', 'class', 'show', 'dev', 's2-eth1'], text=True)
        if 'netem' in qdisc or 'rate 100Mbit ceil 100Mbit' not in classes:
            raise RuntimeError('Restore HTB to 100 Mbps and remove NetEm first')
        links = active_links()
        if not all(available(name, links) for name in (PRIMARY,) + ALTERNATIVE):
            raise RuntimeError('Backbone links not all ACTIVE in ONOS')
        h1.setARP(h9.IP(), h9.MAC())
        h9.setARP(h1.IP(), h1.MAC())
        warmup = h1.cmd('ping -n -q -c 5 -i 0.2 -W 1 192.168.1.9')
        event('WARMUP: ' + warmup.replace('\n', ' '))
        if not re.search(r'(?<!\d)0% packet loss', warmup):
            raise RuntimeError('Warm-up ping did not achieve zero loss')
        for interface, name in [('s2-eth1', 'primary_path.txt'),
                                ('s2-eth2', 'alternative_path.txt')]:
            start_process(['tcpdump', '-nn', '-l', '-tt', '-i', interface,
                           'icmp and host 192.168.1.1 and host 192.168.1.9'], name)
        time.sleep(1)
        if any(p.poll() is not None for p in processes):
            raise RuntimeError('Packet capture failed to start')
        start_process(['stdbuf', '-oL', 'ping', '-n', '-D', '-O', '-i', '0.2',
                       '192.168.1.9'], 'ping.txt', h1)
        origin = time.monotonic()
        last_sample = time.time()
        event('MONITORING_STARTED')
        worker = threading.Thread(target=impairments, name='impairments')
        worker.start()
        count = 0
        sample = 0
        failure_seen = False
        with open(folder / 'metrics.csv', 'w', newline='', buffering=1) as f:
            writer = csv.writer(f)
            writer.writerow(['timestamp', 'elapsed_s', 'sample', 'rtt_ms',
                             'primary_util_percent', 'alternative_util_percent',
                             'degraded_count', 'active_path', 'primary_up', 'decision'])
            while time.monotonic() - origin < END_AT and not stop.is_set():
                links = active_links()
                primary_up = available(PRIMARY, links)
                alt_up = all(available(name, links) for name in ALTERNATIVE)
                if not primary_up and not failure_seen:
                    failure_seen = True
                    event('PRIMARY_LINK_UNAVAILABLE_IN_ONOS')
                result = monitor.sample()
                now = time.time()
                reason = None
                decision = 'MONITOR'
                rtt = None
                primary_util = None
                alt_util = None
                if result is not None:
                    sample += 1
                    rtt = rtt_window(pingfile, last_sample, now)
                    last_sample = now
                    primary_util = result[PRIMARY]['utilization']
                    alt_util = max(result[name]['utilization'] for name in ALTERNATIVE)
                    if not switched and primary_up:
                        degraded = ((rtt is not None and rtt >= RTT_THRESHOLD)
                                    or primary_util >= UTIL_THRESHOLD)
                        count = count + 1 if degraded else 0
                        if (mode == 'preventive' and count >= REQUIRED_SAMPLES
                                and alt_up and alt_util < UTIL_THRESHOLD):
                            reason = 'DEGRADATION_THRESHOLD'
                    if not switched and mode == 'reactive' and primary_up:
                        decision = 'WAIT_FOR_FAILURE'
                # Both modes use the same controller-observed failure fallback.
                if not switched and not primary_up and alt_up:
                    reason = 'LINK_FAILURE'
                if switched:
                    decision = 'OBSERVE_ALTERNATIVE'
                elif reason:
                    decision = 'REROUTE_' + reason
                if result is not None or reason:
                    writer.writerow([now, time.monotonic() - origin,
                                     sample if result is not None else '', rtt,
                                     primary_util, alt_util, count,
                                     'alternative' if switched else 'primary',
                                     primary_up, decision])
                    event(f'SAMPLE {sample} RTT={rtt} UTIL={primary_util} '
                          f'ALT_UTIL={alt_util} COUNT={count} {decision}')
                if reason:
                    event('REROUTE_REQUESTED reason=' + reason)
                    routing.alternative()
                    switched = True
                    event('ALTERNATIVE_FLOW_RULES_ADDED')
                    last_sample = time.time()
                if processes[-1].poll() is not None:
                    raise RuntimeError('Ping process stopped early')
                stop.wait(1)
        if errors:
            raise RuntimeError('; '.join(errors))
        if not failure_attempted:
            raise RuntimeError('Scheduled failure did not occur')
        event('OBSERVATION_FINISHED switched=' + str(switched))
    finally:
        stop.set()
        if worker is not None:
            worker.join()
        for p in processes:
            if p.poll() is None:
                p.send_signal(signal.SIGINT)
        for p in processes:
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        for log in handles:
            log.close()
        if delay_added:
            status = subprocess.call(['tc', 'qdisc', 'del', 'dev', 's2-eth1',
                                      'parent', '5:1', 'handle', '10:'])
            event('DELAY_REMOVED' if status == 0 else 'WARNING_DELAY_CLEANUP_FAILED')
        if failure_attempted:
            try:
                net.configLinkStatus('s1', 's2', 'up')
                event('LINK_RESTORED')
            except Exception as exc:
                event('WARNING_LINK_RESTORE_FAILED: ' + str(exc))
        event('TEST_FINISHED')
        eventfile.close()
        print('Results saved in:', folder)


if 'net' in globals():
    run(net, mode)
else:
    print('Run from the existing Mininet CLI with net and mode supplied.')

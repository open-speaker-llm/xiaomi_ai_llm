#!/bin/sh
set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT_DIR"

PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
    if [ -x ".venv/bin/python" ]; then
        PYTHON=".venv/bin/python"
    else
        PYTHON="python3"
    fi
fi

echo "== Embedded protocol module =="
"$PYTHON" scripts/embed_native_protocol.py --check
"$PYTHON" scripts/embed_native_web.py --check
"$PYTHON" scripts/embed_route_beep.py --check

echo "== Python unit tests =="
"$PYTHON" -m unittest discover -s tests -p 'test_*.py'

echo "== Shell syntax =="
bash -n tools/lx06-route/trial/install.sh
for script in \
    tools/lx06-route/build_trial.sh \
    tools/lx06-route/build_xz_decoder.sh \
    tools/lx06-route/lx06-compare.sh \
    tools/lx06-route/trial/device.sh \
    start_server.sh \
    device/data_init_native_first.sh \
    device/speaker_doctor.sh \
    device/native_first_client.sh \
    device/lib/native_protocol.sh \
    device/lib/native_web.sh \
    device/endpoint_probe/run.sh \
    device/endpoint_probe/run_protocol.sh \
    device/endpoint_probe/build_shadow.sh \
    device/endpoint_probe/run_active.sh \
    device/endpoint_probe/build_active.sh \
    device/endpoint_probe/build_neural_bench.sh \
    device/endpoint_probe/run_neural_shadow.sh \
    device/endpoint_probe/run_neural_pool.sh \
    device/endpoint_probe/build_native_wake.sh \
    device/endpoint_probe/run_native_wake.sh \
    device/endpoint_probe/run_route_client.sh \
    device/endpoint_probe/native_route_restore.sh \
    device/endpoint_probe/native_resident_lease.sh \
    device/endpoint_probe/run_native_wake_session.sh \
    device/native_endpoint/manager.sh \
    device/dirac/build.sh \
    device/dirac/dirac_aplay.sh \
    device/native_asr/build.sh \
    device/native_asr/native_asr.sh \
    device/pcm_tap/build.sh \
    device/pcm_tap/native_pcm_tap.sh \
    device/vad_record.sh \
    device/native_result_timing_probe.sh \
    device/stream_client.sh \
    device/wake_monitor.sh
do
    sh -n "$script"
done

echo "OK"

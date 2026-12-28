"""只在回环地址启动官方 SDK 的测试响应端。无账号和真实音频。"""

import base64
import json

from musegadget.noise.envelope import ApplicationResponse, BodyChunk, ServiceFrame
from musegadget.noise.framing import NoiseFrameDecoder, encode_noise_frames
from musegadget.noise.noise_xx import NoiseXXResponder
from musegadget.noise.transport import decode_request_envelope, encode_response_envelope
from websockets.sync.server import serve


def handle(ws):
    try:
        r = NoiseXXResponder()
        r.initialize()
        ws.send(r.read_message1_and_write_message2(ws.recv(5)))
        r.read_message3(ws.recv(5))
        send, recv = r.split()
        decoder = NoiseFrameDecoder()

        def read():
            while True:
                plain = decoder.decode(recv.decrypt_with_ad(b"", ws.recv(4)))
                if plain is not None:
                    return decode_request_envelope(plain)

        def emit(frame):
            for p in encode_noise_frames(encode_response_envelope(frame)):
                ws.send(send.encrypt_with_ad(b"", p))

        def event(obj):
            data = json.dumps(obj).encode() + b"\n"
            emit(ServiceFrame.body_chunk(1, BodyChunk(data=data[:8])))
            emit(ServiceFrame.body_chunk(1, BodyChunk(data=data[8:])))

        start = read()
        assert (
            start.kind == "request"
            and start.stream_id == 1
            and start.value.verb == "POST"
            and start.value.path.startswith("/voice/realtime?call_id=")
        )
        assert not start.value.end_body
        call_id = start.value.path.split("=")[1]
        first = json.loads(read().value.data)
        assert first["call_id"] == call_id and first["type"] == "hatch.voice.call.start"
        assert json.loads(read().value.data)["type"] == "hatch.voice.capability.offer"
        emit(ServiceFrame.response(1, ApplicationResponse(status=200)))
        event(
            {
                "type": "hatch.voice.session",
                "call_id": call_id,
                "session_id": "test-only",
            }
        )
        n = 0
        while True:
            f = read()
            if f.stream_id == 2:
                assert (
                    f.value.path == "/voice/end-call"
                    and json.loads(f.value.body)["call_id"] == call_id
                )
                assert n >= 2
                emit(
                    ServiceFrame.response(
                        2,
                        ApplicationResponse(
                            status=200,
                            body=b'{"ok":true,"result":{"ok":true}}',
                            end_body=True,
                        ),
                    )
                )
                break
            m = json.loads(f.value.data)
            assert (
                m["type"] == "input_audio_buffer.append"
                and len(base64.b64decode(m["audio"])) == 1920
            )
            n += 1
            if n == 2:
                event({"type": "input_audio_buffer.speech_started", "item_id": "i1"})
                event(
                    {
                        "type": "hatch.voice.turn_started",
                        "item_id": "i1",
                        "submission_message_id": "t1",
                    }
                )
                event(
                    {
                        "type": "continuous_audio_video.delta",
                        "response_id": "r1",
                        "audio_delta": {
                            "audio_frames": base64.b64encode(
                                b"\x01\x02" * 35500
                            ).decode(),
                            "format": {"type": "audio/pcm", "rate": 24000},
                            "num_channels": 1,
                        },
                    }
                )
                event(
                    {
                        "type": "response.done",
                        "response": {"id": "r1", "status": "completed"},
                    }
                )
    finally:
        server.shutdown()


with serve(handle, "127.0.0.1", 0, compression=None, close_timeout=1) as server:
    print(server.socket.getsockname()[1], flush=True)
    server.serve_forever()

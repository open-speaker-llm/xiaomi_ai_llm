"""三轮模拟。只使用测试音频，合成服务对整场通话只接受一次开通和一次结束。"""

import base64
import json

from musegadget.noise.envelope import ApplicationResponse, ServiceFrame


def simulate(read, emit, event, call_id, greet):
    def speech(i):
        event({"type": "input_audio_buffer.speech_started", "item_id": i})

    def turn(i):
        event(
            {
                "type": "hatch.voice.turn_started",
                "item_id": i,
                "submission_message_id": "s" + i,
            }
        )

    def pcm(i, val, size=1920):
        event(
            {
                "type": "continuous_audio_video.delta",
                "response_id": i,
                "audio_delta": {
                    "format": {"type": "audio/pcm", "rate": 24000},
                    "num_channels": 1,
                    "audio_frames": base64.b64encode(bytes([val]) * size).decode(),
                },
            }
        )

    pcm("silence", 0)
    if greet:
        pcm("opening", 42)
        pcm("opening", 43)
    n = 0
    while True:
        f = read()
        if f.stream_id == 2:
            assert f.value.path == "/voice/end-call"
            assert json.loads(f.value.body)["call_id"] == call_id
            assert n >= 11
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
            return
        assert f.stream_id == 1 and f.kind == "body_chunk"
        obj = json.loads(f.value.data)
        assert obj["type"] == "input_audio_buffer.append"
        assert base64.b64decode(obj["audio"]) == bytes([7]) * 1920
        n += 1
        if n == 2:
            speech("1")
            if greet:
                pcm("opening", 99)
            pcm("a", 10, 71000)
            turn("1")
            event(
                {
                    "type": "response.done",
                    "response": {"id": "mapper", "status": "completed"},
                }
            )
        elif n == 5:
            speech("2")
            pcm("a", 99)
            speech("1")
            turn("2")
            pcm("b", 20)
            event({"type": "hatch.voice.switch_input_hold", "held": True})
            event({"type": "hatch.voice.switch_input_hold", "held": False})
        elif n == 8:
            speech("3")
            pcm("b", 99)
            turn("3")
            pcm("c", 30)
            event({"type": "response.completed", "response": {"id": "mapper3"}})
        elif n == 11:
            speech("4")
            event(
                {
                    "type": "conversation.item.input_audio_transcription.completed",
                    "item_id": "4",
                    "content_index": 0,
                    "transcript": "退出 Muse。",
                }
            )

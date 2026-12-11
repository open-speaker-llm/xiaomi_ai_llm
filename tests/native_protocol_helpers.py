"""Load the deployed pure protocol block without executing client startup."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL_FUNCTIONS = {'json_escape', 'json_unicode_decode', 'json_text_unescape',
                      'json_text_field', 'llm_sse_content'}
CAPABILITY_FUNCTIONS = ('lx06_full_active', 'has_native_aivs', 'has_native_guard',
                        'has_native_live_asr', 'has_native_endpoint', 'has_native_think')


def capability_functions(source=None):
    """Load actual capability gates; fixtures still supply the actual slot result."""
    if source is None:
        source = (ROOT / 'device/native_first_client.sh').read_text()
    return '\n'.join(re.search(r'^' + name + r'\(\) \{.*?^\}', source, re.M | re.S).group()
                     for name in CAPABILITY_FUNCTIONS)


def embedded_protocol(source=None):
    if source is None:
        source = (ROOT / 'device/native_first_client.sh').read_text()
    begin = '# BEGIN GENERATED NATIVE PROTOCOL\n'
    end = '# END GENERATED NATIVE PROTOCOL\n'
    if source.count(begin) != 1 or source.count(end) != 1:
        raise ValueError('Expected exactly one generated native protocol block')
    return source.split(begin, 1)[1].split(end, 1)[0]


def embedded_web(source=None):
    if source is None:
        source = (ROOT / 'device/native_first_client.sh').read_text()
    begin = '# BEGIN GENERATED NATIVE WEB\n'
    end = '# END GENERATED NATIVE WEB\n'
    if source.count(begin) != 1 or source.count(end) != 1:
        raise ValueError('Expected exactly one generated native web block')
    return source.split(begin, 1)[1].split(end, 1)[0]

def with_answer_audio_dependencies(names):
    """Include the shared answer lifecycle when loading individual shell entry points."""
    names = tuple(dict.fromkeys((*names, *CAPABILITY_FUNCTIONS)))
    if {'get_native_result_aivs_lab', 'native_route_beep_gate'}.intersection(names):
        names = (*names, 'direct_llm_query')
    if {'handle_llm_dialog', 'send_text_native', 'send_text_and_play', 'route_beep_fire',
        'wait_native_live_asr'}.intersection(names):
        return tuple(dict.fromkeys((*names, 'llm_accept_feedback', 'llm_finish_answer_audio',
                                    'llm_end_beep', 'end_beep_prepare', 'llm_answer_interrupted', 'route_beep_allowed',
                                    'native_dialog_compact', 'wait_llm_history_save')))
    return names

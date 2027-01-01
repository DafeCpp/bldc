"""Compile diagnostic branches from the real HW410 code with a fake clock and PWM."""
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[1]
src = (root / 'motor/mcpwm_foc.c').read_text()

def section(start, end):
    assert src.count(start) == 1, start
    i = src.index(start)
    return src[i:src.index(end, i)]

# Keep all diagnostic code under test in its production source.
math_src = (root / 'motor/foc_math.c').read_text()
i = math_src.index('float foc_correct_encoder(')
blocks = {
    'encoder': math_src[i:math_src.index('\n}', i)+2],
    'api': section('static volatile hfi_diag_result diag;', '\n#endif\n\n/**\n * Switch off all FETs.'),
    'off': section('motor->m_pwm_mode = FOC_PWM_DISABLED;', '\n}'),
    'guard': section('if (mcpwm_foc_diag_active()) {\n\t\tuint32_t us = diag_us();', '\n#endif'),
    'shutdown': section('if (mcpwm_foc_diag_active()) {\n\t\t\ttrace_stop_time', '\n#endif'),
    'enable': section('if (mcpwm_foc_diag_active() && trace_info.start', '\n#endif'),
    'write': section('if (mcpwm_foc_diag_active()) trace_write', '\n#endif'),
    'queue': section('if (mcpwm_foc_diag_active()) {\n\t\t\t\t// is_samp_n', '\n#endif'),
    'timer': section('trace_verify(motor);', '\n#endif'),
    'targets': section('if (mcpwm_foc_diag_active()) {\n\t\t\tid_set_tmp', '\n#endif'),
    'gate': section('bool do_hfi = (conf_now->foc_sensor_mode', '\n\tmotor->m_cc_was_hfi'),
    'voltage': section('float hfi_voltage;\n\t\tif (motor->m_hfi.est_done_cnt', '\n\t\tif (hfi_to_use'),
    'sample': section('if (mcpwm_foc_diag_active()) {\n\t\t\t\t\thfi_diag_status result', ' else\n#endif'),
}
code = (here / 'test.c.in').read_text()
for key, block in blocks.items():
    assert code.count('@'+key+'@') == 1
    code = code.replace('@'+key+'@', block)
with tempfile.TemporaryDirectory() as d:
    Path(d,'ch.h').write_text('typedef uint32_t systime_t;\n')
    exe = Path(d, 'test')
    for bench in [False, True]:
        mode = ['-DHW_HFI_BENCH'] if bench else []
        subprocess.run(['cc',*mode,'-std=c11','-O2','-Wall','-Wextra','-Werror','-I',d,
                    '-I',str(root),'-x','c','-','-lm','-o',str(exe)],
                   input=code,text=True,check=True)
        subprocess.run([exe],check=True)

"""Per-app differences: how to find binaries, which args get intro/resume/direct."""
import shutil


class App:
    key = ''
    title = ''
    binary = ''
    subcommands = set()
    resume_commands = set()
    direct_flags = set()
    resume_flags = set()
    value_flags = set()
    extra_args = []

    def find(self, configured=None):
        if configured:
            return [configured] if isinstance(configured, str) else list(configured)
        found = shutil.which(self.binary)
        return [found] if found else None

    def _walk(self, args):
        i = 0
        while i < len(args):
            a = args[i]
            if a == '--':
                return
            if a.startswith('-') and len(a) > 1:
                yield i, a, True
                i += 2 if (a in self.value_flags and '=' not in a) else 1
                continue
            yield i, a, False
            i += 1

    def classify(self, args):
        """Return 'direct' | 'resume' | 'intro'."""
        resume = False
        for _, a, is_flag in self._walk(args):
            if is_flag:
                flag = a.split('=', 1)[0]
                if flag in self.direct_flags:
                    return 'direct'
                if flag in self.resume_flags:
                    resume = True
                continue
            if a in self.resume_commands:
                return 'resume'
            if a in self.subcommands:
                return 'direct'
            break
        return 'resume' if resume else 'intro'



class Claude(App):
    key = 'claude'
    title = 'Claude Code'
    binary = 'claude'
    subcommands = {
        'doctor', 'update', 'upgrade', 'install', 'auth', 'mcp', 'plugin', 'plugins',
        'project', 'agents', 'attach', 'logs', 'stop', 'kill', 'rm', 'help',
    }
    direct_flags = {
        '-p', '--print', '-h', '--help', '-v', '--version', '--bare',
        '--bg', '--background', '--desktop', '--output-format', '--input-format',
    }
    resume_flags = {'-c', '--continue', '-r', '--resume'}
    value_flags = {
        '--model', '--settings', '--add-dir', '--plugin-dir', '--mcp-config',
        '--permission-mode', '--agents', '--agent', '--session-id', '-n', '--name',
    }


class Codex(App):
    key = 'codex'
    title = 'Codex'
    binary = 'codex'
    extra_args = ['-c', 'tui.effects.welcome=false']
    subcommands = {
        'exec', 'e', 'login', 'logout', 'mcp', 'completion', 'update', 'doctor',
        'help', 'apply', 'a',
    }
    resume_commands = {'resume', 'fork'}
    direct_flags = {'-h', '--help', '-V', '--version', '--no-alt-screen'}
    value_flags = {'-c', '--config', '-m', '--model', '-C', '--cd', '-p', '--profile'}


APPS = {'claude': Claude(), 'codex': Codex()}


def get(name):
    return APPS.get(name.lower())

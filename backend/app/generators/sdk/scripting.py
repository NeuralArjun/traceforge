"""PHP, Ruby and PowerShell SDKs. Captured names are only emitted inside single-quoted literals."""

from app.generators.sdk import model as m

SAMPLE = {"str": "'x'", "int": "1", "float": "1.5", "bool": "true", "any": "'x'"}


def _required(op):
    return op["path_params"] + [p for p in op["query"] + op["headers"] if p["required"]]


def _optional(op):
    return [p for p in op["query"] + op["headers"] if not p["required"]]


# ---------------------------------------------------------------- PHP

PHP_TYPES = {"str": "string", "int": "int", "float": "float", "bool": "bool", "any": "mixed"}


def _php_decode(kind, expr: str) -> str:
    if isinstance(kind, tuple):
        if kind[0] == "model":
            return f"{kind[1]}::fromArray({expr})"
        inner = _php_decode(kind[1], "$item")
        return expr if inner == "$item" else f"array_map(fn ($item) => {inner}, {expr} ?? [])"
    return expr


def php_sdk(ir) -> dict:
    ns, env = m.pascal(ir["slug"]), ir["env"]
    head = f"<?php\n\ndeclare(strict_types=1);\n\nnamespace {ns};\n\n"

    classes = []
    for item in ir["models"]:
        props = "".join(f"    public mixed ${f['name']} = null;\n" for f in item["fields"])
        assigns = []
        for f in item["fields"]:
            raw = f"($data['{f['wire']}'] ?? null)"
            decoded = _php_decode(f["type"], raw)
            assigns.append(f"        $model->{f['name']} = {decoded if decoded == raw else f'{raw} === null ? null : {decoded}'};\n")
        classes.append(
            f"final class {item['name']}\n{{\n{props}\n    public static function fromArray(mixed $data): mixed\n    {{\n"
            f"        if (!is_array($data)) {{\n            return $data;\n        }}\n        $model = new self();\n"
            f"{''.join(assigns)}        return $model;\n    }}\n}}\n")

    methods = []
    for op in ir["operations"]:
        args = [f"{PHP_TYPES[p['type']]} ${p['name']}" for p in _required(op)]
        if op["has_body"]:
            args.append("mixed $body = null")
        args += [f"{'?' + PHP_TYPES[p['type']] if p['type'] != 'any' else 'mixed'} ${p['name']} = null" for p in _optional(op)]
        path = f"'{op['path']}'"
        for p in op["path_params"]:
            path = path.replace("{" + p["wire"] + "}", f"' . rawurlencode((string) ${p['name']}) . '")
        query = ", ".join(f"'{p['wire']}' => ${p['name']}" for p in op["query"])
        headers = ", ".join(f"'{p['wire']}' => ${p['name']}" for p in op["headers"])
        body = "$body" if op["has_body"] else "null"
        methods.append(
            f"    /** {op['method']} {op['path']} */\n"
            f"    public function {m.camel(op['name'])}({', '.join(args)}): mixed\n    {{\n"
            f"        $data = $this->request('{op['method']}', {path}, [{query}], {body}, [{headers}]);\n"
            f"        return {_php_decode(op['response_type'], '$data')};\n    }}\n")

    key = ir["api_key"]
    api_key = ""
    if key:
        line = f"$query['{key['name']}'] = $this->apiKey;" if key["in"] == "query" else f"$headers['{key['name']}'] = $this->apiKey;"
        api_key = f"        if ($this->apiKey) {{\n            {line}\n        }}\n"

    client = head + f'''class ApiException extends \\RuntimeException
{{
    public function __construct(public readonly int $status, public readonly string $body = '')
    {{
        parent::__construct("HTTP {{$status}}: request failed", $status);
    }}
}}

/** Client for {ir['title']}. */
class {ir['client']}
{{
    private string $baseUrl;
    private ?string $token;
    private ?string $apiKey;
    private \\Closure $transport;

    public function __construct(?string $baseUrl = null, ?string $token = null, ?string $apiKey = null,
        public int $maxRetries = 2, ?callable $transport = null, public ?\\Closure $logger = null)
    {{
        $this->baseUrl = rtrim($baseUrl ?? (getenv('{env}_BASE_URL') ?: '{ir['base_url']}'), '/');
        $parts = parse_url($this->baseUrl);
        if (($parts['scheme'] ?? '') !== 'https' && !in_array($parts['host'] ?? '', ['localhost', '127.0.0.1'], true)) {{
            throw new \\InvalidArgumentException('Refusing plain HTTP');
        }}
        $this->token = $token ?? (getenv('{env}_TOKEN') ?: null);
        $this->apiKey = $apiKey ?? (getenv('{env}_API_KEY') ?: null);
        $this->transport = \\Closure::fromCallable($transport ?? [self::class, 'streamTransport']);
    }}

    /** @return array{{0:int,1:array<string,string>,2:string}} */
    private static function streamTransport(string $method, string $url, array $headers, ?string $body): array
    {{
        $lines = [];
        foreach ($headers as $name => $value) {{
            $lines[] = "$name: " . str_replace(["\\r", "\\n"], '', (string) $value);
        }}
        $context = stream_context_create(['http' => ['method' => $method, 'header' => implode("\\r\\n", $lines),
            'content' => $body, 'timeout' => 30, 'follow_location' => 0, 'ignore_errors' => true]]);
        $text = @file_get_contents($url, false, $context);
        if ($text === false) {{
            throw new ApiException(0, 'network error');
        }}
        $status = 0;
        $received = [];
        foreach ($http_response_header as $line) {{
            if (preg_match('#^HTTP/\\S+ (\\d+)#', $line, $match)) {{
                $status = (int) $match[1];
            }} elseif (str_contains($line, ':')) {{
                [$name, $value] = explode(':', $line, 2);
                $received[strtolower($name)] = trim($value);
            }}
        }}
        return [$status, $received, $text];
    }}

    public function request(string $method, string $path, array $query = [], mixed $body = null, array $headers = []): mixed
    {{
        $headers = array_filter($headers, fn ($v) => $v !== null);
        $query = array_map(fn ($v) => is_bool($v) ? ($v ? 'true' : 'false') : $v, array_filter($query, fn ($v) => $v !== null));
        $headers['Accept'] = 'application/json';
        if ($this->token) {{
            $headers['Authorization'] = "Bearer {{$this->token}}";
        }} elseif (getenv('{env}_USERNAME')) {{
            $headers['Authorization'] = 'Basic ' . base64_encode(getenv('{env}_USERNAME') . ':' . getenv('{env}_PASSWORD'));
        }}
{api_key}        if (getenv('{env}_COOKIE')) {{
            $headers['Cookie'] = getenv('{env}_COOKIE');
        }}
        if ($method !== 'GET' && getenv('{env}_CSRF_TOKEN')) {{
            $headers['X-CSRF-Token'] = getenv('{env}_CSRF_TOKEN');
        }}
        $payload = null;
        if ($body !== null) {{
            $payload = json_encode($body, JSON_THROW_ON_ERROR);
            $headers['Content-Type'] = 'application/json';
        }}
        $url = $this->baseUrl . $path . ($query ? '?' . http_build_query($query) : '');
        $idempotent = !in_array($method, ['POST', 'PATCH'], true);

        for ($attempt = 0; ; $attempt++) {{
            [$status, $received, $text] = ($this->transport)($method, $url, $headers, $payload);
            if ($this->logger) {{
                ($this->logger)("$method $path -> $status");
            }}
            if (in_array($status, [429, 502, 503, 504], true) && $idempotent && $attempt < $this->maxRetries) {{
                $wait = $received['retry-after'] ?? null;
                sleep(is_numeric($wait) ? min((int) $wait, 30) : 2 ** $attempt);
                continue;
            }}
            if ($status >= 300) {{
                throw new ApiException($status, $text);
            }}
            if ($text === '') {{
                return null;
            }}
            $decoded = json_decode($text, true);
            return json_last_error() === JSON_ERROR_NONE ? $decoded : $text;
        }}
    }}

{chr(10).join(methods)}}}
'''
    subject = m.test_subject(ir)
    call = f"$client->{m.camel(subject['name'])}({', '.join(SAMPLE[p['type']] for p in _required(subject))})"
    sample = m.example_body(ir, subject).replace("\\", "\\\\").replace("'", "\\'")
    test = f'''<?php

declare(strict_types=1);

require __DIR__ . '/../src/Models.php';
require __DIR__ . '/../src/Client.php';

use {ns}\\ApiException;
use {ns}\\{ir['client']};

function check(bool $condition, string $what): void
{{
    if (!$condition) {{
        fwrite(STDERR, "Failed: $what\\n");
        exit(1);
    }}
}}

$calls = [];
function returning(array $replies, array &$calls): {ir['client']}
{{
    $calls = [];
    return new {ir['client']}('https://api.test', 'test-token', transport: function ($method, $url, $headers) use (&$replies, &$calls) {{
        $calls[] = [$method, $url, $headers];
        return array_shift($replies);
    }});
}}

$client = returning([[200, [], '{sample}']], $calls);
check({call} !== null, 'decoded');
check(str_starts_with($calls[0][1], 'https://api.test/'), 'url');
check($calls[0][2]['Authorization'] === 'Bearer test-token', 'auth');

$client = returning([[404, [], 'missing']], $calls);
try {{
    {call};
    check(false, 'expected ApiException');
}} catch (ApiException $error) {{
    check($error->status === 404, 'status');
}}

$client = returning([[503, ['retry-after' => '0'], ''], [200, [], '{{}}']], $calls);
$client->request('GET', '/health');
check(count($calls) === 2, 'retried');
echo "All tests passed\\n";
'''
    composer = ('{\n  "name": "traceforge/' + ir["slug"] + '-sdk",\n  "version": "0.1.0",\n  "require": {"php": ">=8.1", "ext-json": "*"},\n'
                '  "autoload": {"files": ["src/Models.php", "src/Client.php"]}\n}\n')
    usage = f"require 'vendor/autoload.php';\n\n$client = new \\{ns}\\{ir['client']}(); // reads {env}_* variables\nvar_dump({call});"
    files = m.common_files(ir, "PHP", "composer install", "php tests/ClientTest.php", usage, "php", ["vendor/"])
    files |= {"src/Client.php": client, "src/Models.php": head + "\n".join(classes), "tests/ClientTest.php": test, "composer.json": composer}
    return files


# ---------------------------------------------------------------- Ruby

def _rb_decode(kind, expr: str, depth: int = 0) -> str:
    if isinstance(kind, tuple):
        if kind[0] == "model":
            return f"{kind[1]}.from_hash({expr})"
        item = f"item{depth}"
        inner = _rb_decode(kind[1], item, depth + 1)
        return expr if inner == item else f"Array({expr}).map {{ |{item}| {inner} }}"
    return expr


def ruby_sdk(ir) -> dict:
    mod, name, env = m.pascal(ir["slug"]), ir["module"], ir["env"]

    models = []
    for item in ir["models"]:
        fields = ", ".join(f":{f['name']}" for f in item["fields"])
        assigns = ",\n".join(f"        {f['name']}: {_rb_decode(f['type'], 'data[' + repr(f['wire']) + ']')}" for f in item["fields"])
        models.append(
            f"  {item['name']} = Struct.new({fields}, keyword_init: true) do\n    def self.from_hash(data)\n"
            f"      return data unless data.is_a?(Hash)\n\n      new(\n{assigns}\n      )\n    end\n  end\n")

    methods = []
    for op in ir["operations"]:
        args = [p["name"] for p in _required(op)]
        if op["has_body"]:
            args.append("body = nil")
        args += [f"{p['name']}: nil" for p in _optional(op)]
        path = f"'{op['path']}'"
        for p in op["path_params"]:
            path = path.replace("{" + p["wire"] + "}", f"' + encode({p['name']}) + '")
        query = ", ".join(f"'{p['wire']}' => {p['name']}" for p in op["query"])
        headers = ", ".join(f"'{p['wire']}' => {p['name']}" for p in op["headers"])
        body = "body" if op["has_body"] else "nil"
        signature = f"({', '.join(args)})" if args else ""
        methods.append(
            f"    # {op['method']} {op['path']}\n    def {op['name']}{signature}\n"
            f"      data = request('{op['method']}', {path}, query: {{ {query} }}, body: {body}, headers: {{ {headers} }})\n"
            f"      {_rb_decode(op['response_type'], 'data')}\n    end\n")

    key = ir["api_key"]
    api_key = ""
    if key:
        target = "params" if key["in"] == "query" else "all"
        api_key = f"      {target}['{key['name']}'] = @api_key if @api_key\n"

    client = f'''# frozen_string_literal: true

require 'json'
require 'logger'
require 'net/http'
require 'uri'
require_relative 'models'

module {mod}
  class ApiError < StandardError
    attr_reader :status, :body

    def initialize(status, body = '')
      super("HTTP #{{status}}: request failed")
      @status = status
      @body = body
    end
  end

  # Client for {ir['title']}.
  class {ir['client']}
    RETRY = [429, 502, 503, 504].freeze

    def initialize(base_url: nil, token: nil, api_key: nil, max_retries: 2, transport: nil, logger: Logger.new($stderr, level: :warn))
      @base_url = (base_url || ENV['{env}_BASE_URL'] || '{ir['base_url']}').sub(%r{{/+$}}, '')
      uri = URI(@base_url)
      raise ArgumentError, 'Refusing plain HTTP' unless uri.scheme == 'https' || %w[localhost 127.0.0.1].include?(uri.host)

      @token = token || ENV['{env}_TOKEN']
      @api_key = api_key || ENV['{env}_API_KEY']
      @max_retries = max_retries
      @transport = transport || method(:http_transport)
      @logger = logger
    end

    def request(verb, path, query: {{}}, body: nil, headers: {{}})
      all = headers.compact.transform_values(&:to_s)
      params = query.compact
      all['Accept'] = 'application/json'
      if @token
        all['Authorization'] = "Bearer #{{@token}}"
      elsif ENV['{env}_USERNAME']
        all['Authorization'] = 'Basic ' + ["#{{ENV['{env}_USERNAME']}}:#{{ENV['{env}_PASSWORD']}}"].pack('m0')
      end
{api_key}      all['Cookie'] = ENV['{env}_COOKIE'] if ENV['{env}_COOKIE']
      all['X-CSRF-Token'] = ENV['{env}_CSRF_TOKEN'] if ENV['{env}_CSRF_TOKEN'] && verb != 'GET'
      all['Content-Type'] = 'application/json' unless body.nil?
      url = @base_url + path + (params.empty? ? '' : "?#{{URI.encode_www_form(params)}}")
      idempotent = !%w[POST PATCH].include?(verb)

      attempt = 0
      loop do
        status, received, text = @transport.call(verb, url, all, body.nil? ? nil : JSON.generate(body))
        @logger.debug("#{{verb}} #{{path}} -> #{{status}}")
        if RETRY.include?(status) && idempotent && attempt < @max_retries
          wait = received['retry-after']
          sleep(wait.to_s.match?(/\\A\\d+\\z/) ? [wait.to_i, 30].min : 2**attempt)
          attempt += 1
          next
        end
        raise ApiError.new(status, text) if status >= 300
        return nil if text.nil? || text.empty?

        begin
          return JSON.parse(text)
        rescue JSON::ParserError
          return text
        end
      end
    end

{chr(10).join(methods)}
    private

    def encode(value)
      URI.encode_www_form_component(value.to_s).gsub('+', '%20')
    end

    def http_transport(verb, url, headers, body)
      uri = URI(url)
      response = Net::HTTP.start(uri.host, uri.port, use_ssl: uri.scheme == 'https', open_timeout: 30, read_timeout: 30) do |http|
        http.send_request(verb, uri.request_uri, body, headers)
      end
      [response.code.to_i, {{ 'retry-after' => response['retry-after'] }}, response.body.to_s]
    end
  end
end
'''
    subject = m.test_subject(ir)
    args = ", ".join(SAMPLE[p["type"]] for p in _required(subject))
    call = f"client.{subject['name']}({args})"
    sample = m.example_body(ir, subject).replace("\\", "\\\\").replace("'", "\\\\'")
    test = f'''# frozen_string_literal: true

require 'minitest/autorun'
require_relative '../lib/{name}'

class ClientTest < Minitest::Test
  def client_returning(*replies)
    @calls = []
    transport = lambda do |verb, url, headers, _body|
      @calls << [verb, url, headers]
      replies.shift
    end
    {mod}::{ir['client']}.new(base_url: 'https://api.test', token: 'test-token', transport: transport)
  end

  def test_sends_and_decodes
    client = client_returning([200, {{}}, '{sample}'])
    refute_nil {call}
    assert @calls[0][1].start_with?('https://api.test/')
    assert_equal 'Bearer test-token', @calls[0][2]['Authorization']
  end

  def test_raises_api_error
    client = client_returning([404, {{}}, 'missing'])
    error = assert_raises({mod}::ApiError) {{ {call} }}
    assert_equal 404, error.status
  end

  def test_retries_idempotent_requests
    client = client_returning([503, {{ 'retry-after' => '0' }}, ''], [200, {{}}, '{{}}'])
    client.request('GET', '/health')
    assert_equal 2, @calls.size
  end
end
'''
    gemspec = f'''Gem::Specification.new do |spec|
  spec.name = '{ir['slug']}-sdk'
  spec.version = '0.1.0'
  spec.summary = 'Client for {ir['title']}'
  spec.authors = ['TraceForge']
  spec.files = Dir['lib/**/*.rb']
  spec.required_ruby_version = '>= 3.0'
end
'''
    usage = f"require '{name}'\n\nclient = {mod}::{ir['client']}.new # reads {env}_* variables\np {call}"
    files = m.common_files(ir, "Ruby", f"gem build {name}.gemspec && gem install ./{ir['slug']}-sdk-0.1.0.gem",
                           "ruby test/test_client.rb", usage, "ruby", ["*.gem", "vendor/"])
    files |= {
        f"lib/{name}.rb": f"# frozen_string_literal: true\n\nrequire_relative '{name}/client'\n",
        f"lib/{name}/client.rb": client, f"lib/{name}/models.rb": f"# frozen_string_literal: true\n\nmodule {mod}\n" + "\n".join(models) + "end\n",
        "test/test_client.rb": test, f"{name}.gemspec": gemspec,
    }
    return files


# ---------------------------------------------------------------- PowerShell

PS_TYPES = {"str": "string", "int": "long", "float": "double", "bool": "bool", "any": "object"}


def powershell_sdk(ir) -> dict:
    module, env = m.pascal(ir["slug"]), ir["env"]
    prefix = module[:24]

    classes = []
    for item in ir["models"]:  # children come first, which PowerShell requires
        taken: set[str] = set()
        names = [m.unique(m.pascal(f["wire"]), taken) for f in item["fields"]]
        props = "".join(f"    ${n}\n" for n in names)
        assigns = []
        for f, n in zip(item["fields"], names):
            raw = f"$data.'{f['wire']}'"
            kind = f["type"]
            if isinstance(kind, tuple) and kind[0] == "model":
                value = f"[{kind[1]}]::Parse({raw})"
            elif isinstance(kind, tuple) and isinstance(kind[1], tuple) and kind[1][0] == "model":
                value = f"@(foreach ($item in {raw}) {{ [{kind[1][1]}]::Parse($item) }})"
            else:
                value = raw
            assigns.append(f"        $model.{n} = {value}\n")
        classes.append(
            f"class {item['name']} {{\n{props}\n    static [{item['name']}] Parse($data) {{\n        if ($null -eq $data) {{ return $null }}\n"
            f"        $model = [{item['name']}]::new()\n{''.join(assigns)}        return $model\n    }}\n}}\n")

    functions, exported = [], [f"Connect-{prefix}", f"Invoke-{prefix}Request"]
    for op in ir["operations"]:
        verb = {"GET": "Get", "POST": "New", "PUT": "Set", "PATCH": "Update", "DELETE": "Remove"}.get(op["method"], "Invoke")
        noun = m.pascal(op["name"].split("_", 1)[-1])
        function = f"{verb}-{prefix}{noun}"
        counter = 2
        while function in exported:
            function, counter = f"{verb}-{prefix}{noun}{counter}", counter + 1
        exported.append(function)
        op["ps_name"] = function
        taken: set[str] = {"client", "body"}
        declared, variables = ["[Parameter(Mandatory)] $Client"], {}
        for p in _required(op) + _optional(op):
            variable = m.unique(m.pascal(p["name"]), taken)
            variables[p["wire"]] = variable
            mandatory = "[Parameter(Mandatory)] " if p["required"] else ""
            declared.append(f"{mandatory}[{'Nullable[' + PS_TYPES[p['type']] + ']' if not p['required'] and p['type'] in ('int', 'float', 'bool') else PS_TYPES[p['type']]}] ${variable}")
        if op["has_body"]:
            declared.append("$Body")
        path = f"'{op['path']}'"
        for p in op["path_params"]:
            path = path.replace("{" + p["wire"] + "}", f"' + [uri]::EscapeDataString([string]${variables[p['wire']]}) + '")
        lines = ["    $query = [ordered]@{}", "    $headers = @{}"]
        for group, target in ((op["query"], "query"), (op["headers"], "headers")):
            for p in group:
                lines.append(f"    if ($PSBoundParameters.ContainsKey('{variables[p['wire']]}')) {{ ${target}['{p['wire']}'] = ${variables[p['wire']]} }}")
        body = "$Body" if op["has_body"] else "$null"
        kind = op["response_type"]
        call = f"Invoke-{prefix}Request -Client $Client -Method '{op['method']}' -Path ({path}) -Query $query -Body {body} -Headers $headers"
        if isinstance(kind, tuple) and kind[0] == "model":
            lines.append(f"    return [{kind[1]}]::Parse(({call}))")
        elif isinstance(kind, tuple) and isinstance(kind[1], tuple) and kind[1][0] == "model":
            lines.append(f"    $data = {call}")
            lines.append(f"    foreach ($item in $data) {{ [{kind[1][1]}]::Parse($item) }}")
        else:
            lines.append(f"    return {call}")
        functions.append(f"# {op['method']} {op['path']}\nfunction {function} {{\n    [CmdletBinding()]\n    param({', '.join(declared)})\n"
                         + "\n".join(lines) + "\n}\n")

    key = ir["api_key"]
    api_key = ""
    if key:
        target = "Query" if key["in"] == "query" else "allHeaders"
        api_key = f"    if ($Client.ApiKey) {{ ${target}['{key['name']}'] = $Client.ApiKey }}\n"

    core = f'''# Client for {ir['title']}, generated by TraceForge.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Net.Http

function Connect-{prefix} {{
    [CmdletBinding()]
    param([string]$BaseUrl, [string]$Token, [string]$ApiKey, [int]$MaxRetries = 2, [scriptblock]$Transport)
    if (-not $BaseUrl) {{ $BaseUrl = $env:{env}_BASE_URL }}
    if (-not $BaseUrl) {{ $BaseUrl = '{ir['base_url']}' }}
    $uri = [uri]$BaseUrl
    if ($uri.Scheme -ne 'https' -and $uri.Host -notin @('localhost', '127.0.0.1')) {{ throw 'Refusing plain HTTP' }}
    if (-not $Token) {{ $Token = $env:{env}_TOKEN }}
    if (-not $ApiKey) {{ $ApiKey = $env:{env}_API_KEY }}
    if (-not $Transport) {{
        $Transport = {{
            param($Method, $Url, $Headers, $Body)
            $handler = New-Object System.Net.Http.HttpClientHandler
            $handler.AllowAutoRedirect = $false
            $handler.UseCookies = $false
            $http = New-Object System.Net.Http.HttpClient($handler)
            $http.Timeout = [TimeSpan]::FromSeconds(30)
            try {{
                $request = New-Object System.Net.Http.HttpRequestMessage((New-Object System.Net.Http.HttpMethod($Method)), $Url)
                if ($null -ne $Body) {{ $request.Content = New-Object System.Net.Http.StringContent($Body, [Text.Encoding]::UTF8, 'application/json') }}
                foreach ($name in $Headers.Keys) {{ [void]$request.Headers.TryAddWithoutValidation($name, [string]$Headers[$name]) }}
                $response = $http.SendAsync($request).GetAwaiter().GetResult()
                @{{ Status = [int]$response.StatusCode; RetryAfter = [string]$response.Headers.RetryAfter
                   Body = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() }}
            }} finally {{ $http.Dispose() }}
        }}
    }}
    [pscustomobject]@{{ BaseUrl = $BaseUrl.TrimEnd('/'); Token = $Token; ApiKey = $ApiKey; MaxRetries = $MaxRetries; Transport = $Transport }}
}}

function Invoke-{prefix}Request {{
    [CmdletBinding()]
    param([Parameter(Mandatory)] $Client, [string]$Method = 'GET', [Parameter(Mandatory)] [string]$Path,
          [System.Collections.IDictionary]$Query = @{{}}, $Body, [hashtable]$Headers = @{{}})
    $allHeaders = @{{ Accept = 'application/json' }}
    foreach ($name in $Headers.Keys) {{ $allHeaders[$name] = $Headers[$name] }}
    if ($Client.Token) {{ $allHeaders['Authorization'] = "Bearer $($Client.Token)" }}
    elseif ($env:{env}_USERNAME) {{
        $pair = [Text.Encoding]::UTF8.GetBytes("$($env:{env}_USERNAME):$($env:{env}_PASSWORD)")
        $allHeaders['Authorization'] = 'Basic ' + [Convert]::ToBase64String($pair)
    }}
{api_key}    if ($env:{env}_COOKIE) {{ $allHeaders['Cookie'] = $env:{env}_COOKIE }}
    if ($Method -ne 'GET' -and $env:{env}_CSRF_TOKEN) {{ $allHeaders['X-CSRF-Token'] = $env:{env}_CSRF_TOKEN }}
    $pairs = foreach ($name in $Query.Keys) {{
        if ($null -ne $Query[$name]) {{ [uri]::EscapeDataString($name) + '=' + [uri]::EscapeDataString([string]$Query[$name]) }}
    }}
    $url = $Client.BaseUrl + $Path
    if ($pairs) {{ $url += '?' + (@($pairs) -join '&') }}
    $payload = $null
    if ($null -ne $Body) {{ $payload = ConvertTo-Json $Body -Depth 20 -Compress }}
    $idempotent = $Method -notin @('POST', 'PATCH')

    for ($attempt = 0; ; $attempt++) {{
        $reply = & $Client.Transport $Method $url $allHeaders $payload
        Write-Verbose "$Method $Path -> $($reply.Status)"
        if ($reply.Status -in @(429, 502, 503, 504) -and $idempotent -and $attempt -lt $Client.MaxRetries) {{
            $wait = 0
            if (-not [int]::TryParse([string]$reply.RetryAfter, [ref]$wait)) {{ $wait = [math]::Pow(2, $attempt) }}
            Start-Sleep -Seconds ([math]::Min($wait, 30))
            continue
        }}
        if ($reply.Status -ge 300) {{
            $failure = New-Object System.Exception("HTTP $($reply.Status): request failed")
            $failure.Data['Status'] = $reply.Status
            $failure.Data['Body'] = $reply.Body
            throw $failure
        }}
        if (-not $reply.Body) {{ return $null }}
        try {{ return ConvertFrom-Json $reply.Body }} catch {{ return $reply.Body }}
    }}
}}
'''
    script = "\n".join([core, *classes, *functions]) + f"\nExport-ModuleMember -Function {', '.join(exported)}\n"
    subject = m.test_subject(ir)
    args = []
    taken: set[str] = {"client", "body"}
    for p in _required(subject) + _optional(subject):
        variable = m.unique(m.pascal(p["name"]), taken)
        if p["required"]:
            args.append(f"-{variable} {({'str': chr(39) + 'x' + chr(39), 'int': '1', 'float': '1.5', 'bool': '$true', 'any': chr(39) + 'x' + chr(39)})[p['type']]}")
    call = f"{subject['ps_name']} -Client $client {' '.join(args)}".strip()
    sample = m.example_body(ir, subject).replace("'", "''")
    test = f'''$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\\{module}.psd1') -Force

$script:calls = New-Object System.Collections.ArrayList
$script:replies = New-Object System.Collections.Queue
$transport = {{
    param($Method, $Url, $Headers, $Body)
    [void]$script:calls.Add(@{{ Method = $Method; Url = $Url; Headers = $Headers }})
    $script:replies.Dequeue()
}}
function New-Fake {{
    $script:calls.Clear()
    $script:replies.Clear()
    foreach ($reply in $args) {{ $script:replies.Enqueue($reply) }}
    Connect-{prefix} -BaseUrl 'https://api.test' -Token 'test-token' -Transport $transport
}}
function Assert-That($condition, $what) {{ if (-not $condition) {{ throw "Failed: $what" }} }}

$client = New-Fake @{{ Status = 200; Body = '{sample}' }}
$result = {call}
Assert-That ($null -ne $result) 'decoded'
Assert-That ($script:calls[0].Url.StartsWith('https://api.test/')) 'url'
Assert-That ($script:calls[0].Headers['Authorization'] -eq 'Bearer test-token') 'auth'

$client = New-Fake @{{ Status = 404; Body = 'missing' }}
$status = 0
try {{ {call} }} catch {{ $status = $_.Exception.Data['Status'] }}
Assert-That ($status -eq 404) 'error status'

$client = New-Fake @{{ Status = 503; RetryAfter = '0'; Body = '' }} @{{ Status = 200; Body = '{{}}' }}
$null = Invoke-{prefix}Request -Client $client -Path '/health'
Assert-That ($script:calls.Count -eq 2) 'retried'
Write-Output 'All tests passed'
'''
    manifest = (f"@{{\n    RootModule        = '{module}.psm1'\n    ModuleVersion     = '0.1.0'\n    PowerShellVersion = '5.1'\n"
                f"    Description       = 'Client for {ir['title']}'\n    FunctionsToExport = @({', '.join(repr(e) for e in exported)})\n}}\n")
    usage = f"Import-Module ./{module}.psd1\n$client = Connect-{prefix}   # reads {env}_* variables\n{call}"
    files = m.common_files(ir, "PowerShell", f"Import-Module ./{module}.psd1", "powershell -File tests/Client.Tests.ps1", usage, "powershell", ["*.log"])
    files |= {f"{module}.psm1": script, f"{module}.psd1": manifest, "tests/Client.Tests.ps1": test}
    return files

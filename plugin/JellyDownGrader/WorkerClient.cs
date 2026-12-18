using System.Net.Http.Json;
using System.Text.Json;

namespace JellyDownGrader;

/// <summary>Talks to the worker's HTTP API. Every call sends the shared token.</summary>
public sealed class WorkerClient
{
    private readonly HttpClient _http;
    private readonly PluginConfiguration _config;

    public WorkerClient(HttpClient http, PluginConfiguration config)
    {
        _http = http;
        _config = config;
    }

    private Uri Endpoint(string path) => new(new Uri(_config.WorkerUrl.TrimEnd('/') + "/"), path.TrimStart('/'));

    private HttpRequestMessage Request(HttpMethod method, string path)
    {
        var req = new HttpRequestMessage(method, Endpoint(path));
        req.Headers.Add("X-Jdg-Token", _config.ApiToken);
        return req;
    }

    public async Task<JsonElement> EnqueueAsync(IReadOnlyList<JobSpec> jobs, CancellationToken ct)
    {
        using var req = Request(HttpMethod.Post, "jobs");
        req.Content = JsonContent.Create(jobs, options: JsonOptions);
        using var resp = await _http.SendAsync(req, ct);
        resp.EnsureSuccessStatusCode();
        return await resp.Content.ReadFromJsonAsync<JsonElement>(cancellationToken: ct);
    }

    public async Task<JsonElement> GetAsync(string path, CancellationToken ct)
    {
        using var req = Request(HttpMethod.Get, path);
        using var resp = await _http.SendAsync(req, ct);
        resp.EnsureSuccessStatusCode();
        return await resp.Content.ReadFromJsonAsync<JsonElement>(cancellationToken: ct);
    }

    public async Task<JsonElement> StatusAsync(CancellationToken ct)
    {
        using var req = Request(HttpMethod.Get, "status");
        using var resp = await _http.SendAsync(req, ct);
        resp.EnsureSuccessStatusCode();
        return await resp.Content.ReadFromJsonAsync<JsonElement>(cancellationToken: ct);
    }

    public async Task<JsonElement> PostAsync(string path, CancellationToken ct)
    {
        using var req = Request(HttpMethod.Post, path);
        using var resp = await _http.SendAsync(req, ct);
        resp.EnsureSuccessStatusCode();
        return await resp.Content.ReadFromJsonAsync<JsonElement>(cancellationToken: ct);
    }

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);
}

/// <summary>One job as the worker's /jobs endpoint expects it.</summary>
public sealed record JobSpec(
    string item_id,
    string kind,
    string path,
    string? series_id,
    int? season,
    int? episode,
    bool season_complete);

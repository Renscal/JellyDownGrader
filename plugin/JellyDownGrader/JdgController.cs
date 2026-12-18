using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;

namespace JellyDownGrader;

/// <summary>
/// Admin endpoints used by the plugin's dashboard page and by scripts.
/// All require the Jellyfin admin ("RequiresElevation") policy.
/// </summary>
[ApiController]
[Route("Jdg")]
[Authorize(Policy = "RequiresElevation")]
public sealed class JdgController : ControllerBase
{
    private readonly MediaBrowser.Controller.Library.ILibraryManager _library;
    private readonly IHttpClientFactory _httpFactory;

    public JdgController(MediaBrowser.Controller.Library.ILibraryManager library, IHttpClientFactory httpFactory)
    {
        _library = library;
        _httpFactory = httpFactory;
    }

    private WorkerClient Worker() =>
        new(_httpFactory.CreateClient("jdg"), Plugin.Instance!.Configuration);

    private string? AdminToken() =>
        Request.Headers["X-Emby-Token"].FirstOrDefault()
        ?? Request.Headers["X-MediaBrowser-Token"].FirstOrDefault();

    private Uri JellyfinBase() => new($"{Request.Scheme}://{Request.Host}");

    private static bool Enabled => Plugin.Instance!.Configuration.Enabled;

    private static IActionResult Disabled() =>
        new ObjectResult(new { error = "JellyDownGrader is disabled in its settings." }) { StatusCode = 409 };

    /// <summary>Builds the ordered queue from the library and sends it to the worker.</summary>
    [HttpPost("Queue")]
    public async Task<IActionResult> Queue(CancellationToken ct)
    {
        if (!Enabled) return Disabled();
        var builder = new QueueBuilder(_library, _httpFactory, Plugin.Instance!.Configuration);
        var jobs = await builder.BuildAsync(DateTime.UtcNow, JellyfinBase(), AdminToken(), ct);
        var result = await Worker().EnqueueAsync(jobs, ct);
        return Ok(new { queued = jobs.Count, worker = result });
    }

    /// <summary>Storage saved by processed files that still exist on the share. Read-only, so it works while disabled.</summary>
    [HttpGet("Stats")]
    public async Task<IActionResult> Stats(CancellationToken ct) =>
        Ok(await Worker().GetAsync("stats", ct));

    [HttpGet("Status")]
    public async Task<IActionResult> Status(CancellationToken ct)
    {
        if (!Enabled) return Ok(new { enabled = false });
        return Ok(new { enabled = true, status = await Worker().StatusAsync(ct) });
    }

    /// <summary>User pause: the worker stops and any waiting library refresh runs.</summary>
    [HttpPost("Pause")]
    public async Task<IActionResult> Pause(CancellationToken ct)
    {
        if (!Enabled) return Disabled();
        return Ok(await Worker().PostAsync("pause", ct));
    }

    [HttpPost("Resume")]
    public async Task<IActionResult> Resume(CancellationToken ct)
    {
        if (!Enabled) return Disabled();
        return Ok(await Worker().PostAsync("resume", ct));
    }

    [HttpPost("RetryErrors")]
    public async Task<IActionResult> RetryErrors(CancellationToken ct)
    {
        if (!Enabled) return Disabled();
        return Ok(await Worker().PostAsync("retry-errors", ct));
    }
}

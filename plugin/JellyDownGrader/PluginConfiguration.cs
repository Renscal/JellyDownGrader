using MediaBrowser.Model.Plugins;

namespace JellyDownGrader;

/// <summary>Settings shown on the plugin's configuration page.</summary>
public class PluginConfiguration : BasePluginConfiguration
{
    /// <summary>
    /// Master switch. When false the plugin refuses queue, pause, resume and retry
    /// actions, and the worker is paused. Read on every request, so no restart is needed.
    /// </summary>
    public bool Enabled { get; set; } = true;

    /// <summary>Base URL of the worker's API, for example http://192.168.1.20:8787.</summary>
    public string WorkerUrl { get; set; } = "http://127.0.0.1:8787";

    /// <summary>Shared secret; must equal [worker] api_token in jdg.toml.</summary>
    public string ApiToken { get; set; } = string.Empty;

    /// <summary>Window for the play-count fallback used to order series.</summary>
    public int PopularityWindowDays { get; set; } = 7;

    /// <summary>A series added within this many days counts as recent.</summary>
    public int RecentSeriesDays { get; set; } = 7;

    /// <summary>Playback Reporting plugin must be installed for the play-count fallback.</summary>
    public bool UsePlaybackReporting { get; set; } = true;
}

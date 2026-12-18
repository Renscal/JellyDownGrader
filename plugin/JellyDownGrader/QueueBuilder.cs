using System.Net.Http.Json;
using System.Text.Json;
using MediaBrowser.Controller.Entities;
using MediaBrowser.Controller.Entities.Movies;
using MediaBrowser.Controller.Entities.TV;
using MediaBrowser.Controller.Library;
using Jellyfin.Data.Enums;
using MediaBrowser.Model.Entities;

namespace JellyDownGrader;

/// <summary>
/// Builds the ordered job list from the Jellyfin library. Items that are
/// already in the pre-made form (MP4, 720p, H.264, one AAC track) are skipped.
/// </summary>
public sealed class QueueBuilder
{
    private readonly ILibraryManager _library;
    private readonly IHttpClientFactory _httpFactory;
    private readonly PluginConfiguration _config;

    public QueueBuilder(ILibraryManager library, IHttpClientFactory httpFactory, PluginConfiguration config)
    {
        _library = library;
        _httpFactory = httpFactory;
        _config = config;
    }

    /// <param name="jellyfinBase">Jellyfin's own address, used for the Playback Reporting query.</param>
    /// <param name="adminToken">The calling admin's token, which authorises that query.</param>
    public async Task<IReadOnlyList<JobSpec>> BuildAsync(
        DateTime now, Uri jellyfinBase, string? adminToken, CancellationToken ct)
    {
        var movies = _library.GetItemList(new InternalItemsQuery
        {
            IncludeItemTypes = new[] { BaseItemKind.Movie },
            Recursive = true,
        }).OfType<Movie>().Where(m => NeedsProcessing(m)).ToList();

        var episodes = _library.GetItemList(new InternalItemsQuery
        {
            IncludeItemTypes = new[] { BaseItemKind.Episode },
            Recursive = true,
        }).OfType<Episode>().Where(e => NeedsProcessing(e) && e.SeriesId != Guid.Empty).ToList();

        var series = _library.GetItemList(new InternalItemsQuery
        {
            IncludeItemTypes = new[] { BaseItemKind.Series },
            Recursive = true,
        }).OfType<Series>().ToList();

        var playsByItem = _config.UsePlaybackReporting
            ? await PlayCountsAsync(_config.PopularityWindowDays, jellyfinBase, adminToken, ct)
            : new Dictionary<string, int>();

        var movieJobs = Ordering.OrderMovies(movies.Select(m => new Ordering.MovieItem(
                m.Id.ToString("N"), m.Path ?? string.Empty, m.DateCreated)))
            .Select(m => new JobSpec(m.Id, "movie", m.Path, null, null, null, false))
            .ToList();

        var seriesIds = Ordering.OrderSeries(
            series.Select(s => new Ordering.SeriesItem(
                s.Id.ToString("N"),
                s.DateCreated,
                SumPlays(playsByItem, episodes, s.Id))),
            now, _config.RecentSeriesDays);

        var episodeItems = episodes.Select(e => new Ordering.EpisodeItem(
            e.Id.ToString("N"), e.Path ?? string.Empty, e.SeriesId.ToString("N"),
            e.ParentIndexNumber ?? 0, e.IndexNumber ?? 0)).ToList();

        var jobs = new List<JobSpec>(movieJobs);
        foreach (var seriesId in seriesIds)
        {
            var ordered = Ordering.OrderEpisodes(episodeItems.Where(e => e.SeriesId == seriesId)).ToList();
            for (var i = 0; i < ordered.Count; i++)
            {
                var ep = ordered[i];
                // Last episode of its season in this series' queue.
                var seasonComplete = i == ordered.Count - 1
                    || ordered[i + 1].Season != ep.Season;
                jobs.Add(new JobSpec(ep.Id, "episode", ep.Path, seriesId, ep.Season, ep.Episode, seasonComplete));
            }
        }
        return jobs;
    }

    /// <summary>
    /// True if the item still needs processing. Already-prepared files are
    /// MP4 with H.264 video at 720p and a single AAC audio track.
    /// </summary>
    public static bool NeedsProcessing(BaseItem item)
    {
        if (string.IsNullOrEmpty(item.Path) || !File.Exists(item.Path)) return false;
        var streams = item.GetMediaStreams();
        var video = streams.FirstOrDefault(s => s.Type == MediaStreamType.Video);
        var audio = streams.Where(s => s.Type == MediaStreamType.Audio).ToList();
        var container = Path.GetExtension(item.Path).TrimStart('.').ToLowerInvariant();
        var prepared = (container == "mp4" || container == "m4v")
            && video is not null && video.Codec == "h264" && video.Height == 720
            && audio.Count == 1 && audio[0].Codec == "aac";
        return !prepared;
    }

    private static int SumPlays(Dictionary<string, int> plays, IEnumerable<Episode> episodes, Guid seriesId)
    {
        var total = 0;
        foreach (var ep in episodes.Where(e => e.SeriesId == seriesId))
        {
            if (plays.TryGetValue(ep.Id.ToString("N"), out var n)) total += n;
        }
        return total;
    }

    /// <summary>
    /// Play counts per item over the window, from the Playback Reporting
    /// plugin's query endpoint. Returns an empty map if the plugin is missing.
    /// </summary>
    private async Task<Dictionary<string, int>> PlayCountsAsync(
        int days, Uri jellyfinBase, string? adminToken, CancellationToken ct)
    {
        var result = new Dictionary<string, int>();
        try
        {
            var http = _httpFactory.CreateClient("jdg");
            var since = DateTime.UtcNow.AddDays(-days).ToString("yyyy-MM-dd HH:mm:ss");
            var sql = "SELECT ItemId, COUNT(*) AS Plays FROM PlaybackActivity " +
                      $"WHERE DateCreated >= '{since}' GROUP BY ItemId";
            using var req = new HttpRequestMessage(HttpMethod.Post,
                new Uri(jellyfinBase, "/user_usage_stats/submit_custom_query"))
            {
                Content = JsonContent.Create(new { CustomQueryString = sql, ReplaceUserId = false }),
            };
            if (!string.IsNullOrEmpty(adminToken)) req.Headers.Add("X-Emby-Token", adminToken);
            using var resp = await http.SendAsync(req, ct);
            if (!resp.IsSuccessStatusCode) return result;
            using var doc = await JsonDocument.ParseAsync(await resp.Content.ReadAsStreamAsync(ct), cancellationToken: ct);
            foreach (var row in doc.RootElement.GetProperty("results").EnumerateArray())
            {
                var cols = row.EnumerateArray().ToList();
                if (cols.Count >= 2 && cols[0].ValueKind == JsonValueKind.String)
                {
                    result[cols[0].GetString()!.Replace("-", "")] = cols[1].GetInt32();
                }
            }
        }
        catch (Exception)
        {
            // Plugin missing or unreachable: fall back to recency-only ordering.
        }
        return result;
    }
}

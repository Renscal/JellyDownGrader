namespace JellyDownGrader;

/// <summary>
/// Queue ordering rules. Mirrors worker/jdg/ordering.py so both sides agree.
///
/// 1. Movies, newest added first.
/// 2. Series, one at a time, episodes in season and episode order.
///    - If any series was added in the last <c>recentDays</c>, series are
///      ordered newest added first.
///    - Otherwise they are ordered by play count in the window, newest added
///      as the tiebreak.
/// </summary>
public static class Ordering
{
    public sealed record MovieItem(string Id, string Path, DateTime DateAdded);

    public sealed record SeriesItem(string Id, DateTime DateAdded, int PlaysInWindow);

    public sealed record EpisodeItem(string Id, string Path, string SeriesId, int Season, int Episode);

    /// <summary>Movie items in processing order.</summary>
    public static IReadOnlyList<MovieItem> OrderMovies(IEnumerable<MovieItem> movies) =>
        movies.OrderByDescending(m => m.DateAdded).ToList();

    /// <summary>Series ids in processing order.</summary>
    public static IReadOnlyList<string> OrderSeries(
        IEnumerable<SeriesItem> series, DateTime now, int recentDays)
    {
        var list = series.ToList();
        var cutoff = now.AddDays(-recentDays);
        if (list.Any(s => s.DateAdded >= cutoff))
        {
            return list.OrderByDescending(s => s.DateAdded).Select(s => s.Id).ToList();
        }
        return list
            .OrderByDescending(s => s.PlaysInWindow)
            .ThenByDescending(s => s.DateAdded)
            .Select(s => s.Id)
            .ToList();
    }

    /// <summary>Episodes of one series in season and episode order.</summary>
    public static IReadOnlyList<EpisodeItem> OrderEpisodes(IEnumerable<EpisodeItem> episodes) =>
        episodes.OrderBy(e => e.Season).ThenBy(e => e.Episode).ToList();
}

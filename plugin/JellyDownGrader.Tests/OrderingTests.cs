using JellyDownGrader;
using Xunit;

namespace JellyDownGrader.Tests;

public class OrderingTests
{
    private static readonly DateTime Now = new(2026, 12, 18, 12, 0, 0);

    [Fact]
    public void Movies_are_newest_added_first()
    {
        var ordered = Ordering.OrderMovies(new[]
        {
            new Ordering.MovieItem("old", "/a", Now.AddDays(-30)),
            new Ordering.MovieItem("new", "/b", Now.AddDays(-1)),
        });
        Assert.Equal(new[] { "new", "old" }, ordered.Select(m => m.Id));
    }

    [Fact]
    public void Recent_series_are_ordered_newest_added_first()
    {
        var ids = Ordering.OrderSeries(new[]
        {
            new Ordering.SeriesItem("older", Now.AddDays(-3), 999),
            new Ordering.SeriesItem("newest", Now.AddDays(-1), 0),
        }, Now, 7);
        Assert.Equal(new[] { "newest", "older" }, ids);
    }

    [Fact]
    public void Without_recent_series_plays_in_window_decide_order()
    {
        var ids = Ordering.OrderSeries(new[]
        {
            new Ordering.SeriesItem("quiet", Now.AddDays(-40), 2),
            new Ordering.SeriesItem("popular", Now.AddDays(-60), 50),
        }, Now, 7);
        Assert.Equal(new[] { "popular", "quiet" }, ids);
    }

    [Fact]
    public void Episodes_are_ordered_by_season_then_episode()
    {
        var ordered = Ordering.OrderEpisodes(new[]
        {
            new Ordering.EpisodeItem("s2e1", "/", "s", 2, 1),
            new Ordering.EpisodeItem("s1e10", "/", "s", 1, 10),
            new Ordering.EpisodeItem("s1e2", "/", "s", 1, 2),
        });
        Assert.Equal(new[] { "s1e2", "s1e10", "s2e1" }, ordered.Select(e => e.Id));
    }
}

using MediaBrowser.Common.Configuration;
using MediaBrowser.Common.Plugins;
using MediaBrowser.Model.Plugins;
using MediaBrowser.Model.Serialization;

namespace JellyDownGrader;

public class Plugin : BasePlugin<PluginConfiguration>, IHasWebPages
{
    public Plugin(IApplicationPaths appPaths, IXmlSerializer xmlSerializer)
        : base(appPaths, xmlSerializer)
    {
        Instance = this;
    }

    public override string Name => "JellyDownGrader";

    public override Guid Id => Guid.Parse("8f2b6c1e-4d7a-4b9e-9c3a-5e1f0a7d2b11");

    public override string Description =>
        "Hands library items to a worker that pre-encodes them for browser playback.";

    public static Plugin? Instance { get; private set; }

    public IEnumerable<PluginPageInfo> GetPages()
    {
        yield return new PluginPageInfo
        {
            Name = "JellyDownGrader",
            EmbeddedResourcePath = $"{GetType().Namespace}.Configuration.configPage.html",
        };
        yield return new PluginPageInfo
        {
            Name = "JellyDownGraderQueue",
            EmbeddedResourcePath = $"{GetType().Namespace}.Configuration.queuePage.html",
            DisplayName = "JellyDownGrader queue",
            EnableInMainMenu = true,
            MenuSection = "server",
        };
    }
}

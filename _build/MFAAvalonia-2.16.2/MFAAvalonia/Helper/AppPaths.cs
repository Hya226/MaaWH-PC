using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;

namespace MFAAvalonia.Helper;

public static class AppPaths
{
    private static bool _initialized;
    // 本进程的启动时刻：清理更新回滚目录时用它区分「上一进程遗留的」和「本进程正在用的」
    private static DateTime _initializedAtUtc = DateTime.UtcNow;
    private static string _configDirectory = string.Empty;
    private static string _logsDirectory = string.Empty;
    private static string _tempDirectory = string.Empty;

    public static string InstallRoot => AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
    public static string DataRoot { get; private set; } = InstallRoot;
    public static string ConfigDirectory => string.IsNullOrWhiteSpace(_configDirectory)
        ? Path.Combine(InstallRoot, "config")
        : _configDirectory;
    public static string InstancesDirectory => Path.Combine(ConfigDirectory, "instances");
    public static string ResourceDirectory => Path.Combine(DataRoot, "resource");
    public static string AgentDirectory => Path.Combine(DataRoot, "agent");
    public static string LogsDirectory => string.IsNullOrWhiteSpace(_logsDirectory)
        ? Path.Combine(InstallRoot, "logs")
        : _logsDirectory;
    public static string TempDirectory => string.IsNullOrWhiteSpace(_tempDirectory)
        ? Path.Combine(InstallRoot, "temp")
        : _tempDirectory;
    public static string TempResourceDirectory => Path.Combine(TempDirectory, "temp_res");
    public static string TempMfaDirectory => Path.Combine(TempDirectory, "temp_mfa");
    public static string TempMaaFwDirectory => Path.Combine(TempDirectory, "temp_maafw");
    public static string InterfaceJsonPath => Path.Combine(DataRoot, "interface.json");
    public static string InterfaceJsoncPath => Path.Combine(DataRoot, "interface.jsonc");
    public static string GlobalConfigPath => Path.Combine(Path.GetDirectoryName(ConfigDirectory) ?? InstallRoot, "appsettings.json");
    public static string ChangesPath => Path.Combine(DataRoot, "changes.json");
    public static string BackupDirectory => Path.Combine(DataRoot, "backup");
    public static bool IsUsingIndependentDataRoot => !string.Equals(DataRoot, InstallRoot, StringComparison.OrdinalIgnoreCase);
    public static bool IsUsingLocalConfigDirectory => string.Equals(
        ConfigDirectory.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar),
        Path.Combine(InstallRoot, "config").TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar),
        StringComparison.OrdinalIgnoreCase);

    public static void Initialize()
    {
        if (_initialized)
            return;

        _initializedAtUtc = DateTime.UtcNow;
        DataRoot = InstallRoot;
        _configDirectory = ResolveConfigDirectory();
        _logsDirectory = ResolveLogsDirectory();
        _tempDirectory = ResolveTempDirectory();

        Directory.CreateDirectory(ConfigDirectory);
        Directory.CreateDirectory(InstancesDirectory);
        Directory.CreateDirectory(ResourceDirectory);
        Directory.CreateDirectory(AgentDirectory);
        Directory.CreateDirectory(LogsDirectory);
        Directory.CreateDirectory(TempDirectory);
        Directory.CreateDirectory(BackupDirectory);

        LogInitializationStatus();

        _initialized = true;
    }

    private static string ResolveConfigDirectory()
    {
        var installConfig = Path.Combine(InstallRoot, "config");
        if (CanUseDirectory(installConfig))
            return installConfig;

        return installConfig;
    }

    private static string ResolveLogsDirectory()
    {
        var installLogs = Path.Combine(InstallRoot, "logs");
        if (CanUseDirectory(installLogs))
            return installLogs;

        return installLogs;
    }

    private static string ResolveTempDirectory()
    {
        var installTemp = Path.Combine(InstallRoot, "temp");
        if (CanUseDirectory(installTemp))
            return installTemp;

        return installTemp;
    }

    private static bool CanUseDirectory(string path)
    {
        try
        {
            Directory.CreateDirectory(path);
            var probePath = Path.Combine(path, ".write_probe");
            File.WriteAllText(probePath, DateTime.UtcNow.ToString("O"));
            File.Delete(probePath);
            return true;
        }
        catch
        {
            return false;
        }
    }

    private static void LogInitializationStatus()
    {
        try
        {
            LoggerHelper.Info($"应用安装目录：{InstallRoot}");
            LoggerHelper.Info($"应用数据目录：{DataRoot}");
            LoggerHelper.Info($"是否使用独立数据目录：{IsUsingIndependentDataRoot}");
            LoggerHelper.Info($"配置目录：{ConfigDirectory}");
            LoggerHelper.Info($"是否使用本地配置目录：{IsUsingLocalConfigDirectory}");
            LoggerHelper.Info($"日志目录：{LogsDirectory}");

            var backupCount = Directory.Exists(DataRoot)
                ? Directory.EnumerateFiles(DataRoot, "*.backupMFA", SearchOption.AllDirectories).Count()
                : 0;
            var tempDirExists = Directory.Exists(TempDirectory);
            LoggerHelper.Info($"备份文件数量：{backupCount}");
            LoggerHelper.Info($"临时目录是否存在：{tempDirExists}");
        }
        catch
        {
            // Avoid breaking startup for diagnostics.
        }
    }

    /// <summary>
    /// MaaWH-PC 补丁：清理应用内更新遗留的回滚目录 temp/temp_res/update_rollback_*。更新提交时旧进程
    /// 还占用其中的旧 exe/dll 删不掉；重启后旧进程很快退出，所以在后台重试几轮再删。任务内部自行兜底，不向外抛。
    /// </summary>
    public static async Task CleanupUpdateRollbackDirectoriesAsync(int maxAttempts = 12, int delayMs = 5000)
    {
        for (var attempt = 1; attempt <= maxAttempts; attempt++)
        {
            int remaining;
            try
            {
                // 只在首轮和末轮打印明细，避免删不掉的目录每次启动刷十几条警告
                remaining = DeleteUpdateRollbackDirectories(verbose: attempt == 1 || attempt == maxAttempts);
            }
            catch (Exception ex)
            {
                LoggerHelper.Warning($"清理更新回滚目录失败：原因={ex.Message}");
                remaining = -1;
            }
            if (remaining == 0)
                return;
            try
            {
                await Task.Delay(delayMs);
            }
            catch
            {
                return;
            }
        }
    }

    /// <summary>删除全部回滚目录，返回没能删掉的个数。只删本进程启动之前创建的——本进程里
    /// 正在进行的更新事务也会建这种目录，不能误删它的回滚数据</summary>
    private static int DeleteUpdateRollbackDirectories(bool verbose)
    {
        if (!Directory.Exists(TempResourceDirectory))
            return 0;
        var remaining = 0;
        foreach (var dir in Directory.EnumerateDirectories(TempResourceDirectory, "update_rollback_*"))
        {
            if (Directory.GetCreationTimeUtc(dir) >= _initializedAtUtc)
                continue;
            try
            {
                Directory.Delete(dir, true);
                LoggerHelper.Info($"已清理更新回滚目录：目录={dir}");
            }
            catch (Exception ex)
            {
                remaining++;
                if (verbose)
                    LoggerHelper.Warning($"清理更新回滚目录未完成（稍后重试）：目录={dir}，原因={ex.Message}");
            }
        }
        return remaining;
    }

    public static void CleanupObsoleteExecutableBackups(Action<string>? logInfo = null, Action<string>? logWarning = null)
    {
        try
        {
            if (!Directory.Exists(InstallRoot))
                return;

            foreach (var backupFile in Directory.EnumerateFiles(InstallRoot, "*.backupMFA", SearchOption.TopDirectoryOnly))
            {
                try
                {
                    File.SetAttributes(backupFile, FileAttributes.Normal);
                    File.Delete(backupFile);
                    logInfo?.Invoke($"已清理 backupMFA 文件：文件={backupFile}");
                }
                catch (Exception ex)
                {
                    logWarning?.Invoke($"清理 backupMFA 文件失败：文件={backupFile}，原因={ex.Message}");
                }
            }

            // MaaWH-PC 补丁：.NET 安装器从 v0.3.1 起移到 redist\。应用内更新是覆盖式写入，不会删除
            // 旧版留在包根的安装器；而壳靠「MFAAvalonia.dll 同目录下的可执行文件」决定更新后重启谁，
            // 包根多一个 exe 在部分文件系统上会被误认成主程序——所以这里顺手清掉旧副本
            if (Directory.Exists(Path.Combine(InstallRoot, "redist"))
                && Directory.GetFiles(Path.Combine(InstallRoot, "redist"), "windowsdesktop-runtime-*.exe", SearchOption.TopDirectoryOnly).Length > 0)
            {
                foreach (var staleInstaller in Directory.GetFiles(InstallRoot, "windowsdesktop-runtime-*.exe", SearchOption.TopDirectoryOnly))
                {
                    try
                    {
                        File.SetAttributes(staleInstaller, FileAttributes.Normal);
                        File.Delete(staleInstaller);
                        logInfo?.Invoke($"已清理旧版残留在包根的 .NET 安装器：文件={staleInstaller}");
                    }
                    catch (Exception ex)
                    {
                        logWarning?.Invoke($"清理包根旧 .NET 安装器失败：文件={staleInstaller}，原因={ex.Message}");
                    }
                }
            }
        }
        catch (Exception ex)
        {
            logWarning?.Invoke($"处理旧主程序 backupMFA 清理失败：原因={ex.Message}");
        }
    }
}

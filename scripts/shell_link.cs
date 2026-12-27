using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;

namespace CodexMonitor
{
    // IShellLinkW uses UTF-16 regardless of the system code page.
    [ComImport, Guid("000214F9-0000-0000-C000-000000000046")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IShellLinkW
    {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int capacity, IntPtr findData, uint flags);
        void GetIDList(out IntPtr pidl);
        void SetIDList(IntPtr pidl);
        void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int capacity);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int capacity);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string path);
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int capacity);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetHotkey(out ushort hotkey);
        void SetHotkey(ushort hotkey);
        void GetShowCmd(out int command);
        void SetShowCmd(int command);
        void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int capacity, out int index);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string path, int index);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string path, uint reserved);
        void Resolve(IntPtr window, uint flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string path);
    }

    public sealed class DesktopShortcut
    {
        private static readonly Type ShellLink = Type.GetTypeFromCLSID(
            new Guid("00021401-0000-0000-C000-000000000046"));

        public string TargetPath { get; private set; }
        public string Arguments { get; private set; }

        public static DesktopShortcut Read(string file)
        {
            var link = (IShellLinkW)Activator.CreateInstance(ShellLink);
            try
            {
                ((IPersistFile)link).Load(file, 0);
                var target = new StringBuilder(32768);
                var arguments = new StringBuilder(32768);
                link.GetPath(target, target.Capacity, IntPtr.Zero, 0);
                link.GetArguments(arguments, arguments.Capacity);
                return new DesktopShortcut { TargetPath = target.ToString(), Arguments = arguments.ToString() };
            }
            finally { Marshal.FinalReleaseComObject(link); }
        }

        public static void Write(string file, string target, string directory, string arguments, string icon)
        {
            var link = (IShellLinkW)Activator.CreateInstance(ShellLink);
            try
            {
                link.SetPath(target);
                link.SetWorkingDirectory(directory);
                link.SetArguments(arguments);
                link.SetIconLocation(icon, 0);
                link.SetDescription("ChatGPT with Codex Monitor inline status bar");
                ((IPersistFile)link).Save(file, true);
            }
            finally { Marshal.FinalReleaseComObject(link); }
        }
    }
}

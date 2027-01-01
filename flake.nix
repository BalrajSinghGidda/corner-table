{
  description = "Corner Table — one GTK4 window for all of Balraj's Muses";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { self, nixpkgs, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
        pythonEnv = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
      in
      {
        packages.default = pkgs.stdenv.mkDerivation {
          pname = "corner-table";
          version = "0.1.0";
          src = self;

          nativeBuildInputs = [ pkgs.wrapGAppsHook4 pkgs.makeWrapper ];
          buildInputs = [
            pythonEnv
            pkgs.gtk4
            pkgs.libadwaita
            pkgs.webkitgtk_6_0
            pkgs.glib
            pkgs.gobject-introspection
            # WebKitGTK TLS: without glib-networking's GIO module
            # every https load fails "TLS support is not available"
            pkgs.glib-networking
            pkgs.cacert
            # WebKitGTK media: muse.ai hangs mid-load (frozen page,
            # dead clicks, system lag) when GStreamer elements like
            # appsink/autoaudiosink are missing (NixOS 2027-01-02);
            # Arch had them system-wide.
            pkgs.gst_all_1.gstreamer
            pkgs.gst_all_1.gst-plugins-base
            pkgs.gst_all_1.gst-plugins-good
            pkgs.gst_all_1.gst-plugins-bad
            pkgs.gst_all_1.gst-libav
          ];

          dontBuild = true;

          installPhase = ''
            runHook preInstall
            install -Dm755 corner_table.py $out/bin/corner-table
            install -Dm755 corner-table-toggle $out/bin/corner-table-toggle
            install -Dm644 data/ai.muse.CornerTable.desktop \
              $out/share/applications/ai.muse.CornerTable.desktop
            for s in 32 48 64 96 144 192 256 512; do
              install -Dm644 data/icons/$s.png \
                $out/share/icons/hicolor/''${s}x''${s}/apps/ai.muse.CornerTable.png
            done
            install -Dm644 LICENSE $out/share/licenses/corner-table/LICENSE
            runHook postInstall
          '';

          # GI typelibs for Gtk4/Adw/WebKit6 come via wrapGAppsHook4 +
          # buildInputs; make sure the interpreter is the pygobject one.
          preFixup = ''
            gappsWrapperArgs+=(
              --prefix PATH : ${pkgs.lib.makeBinPath [ pythonEnv ]}
              --prefix GIO_EXTRA_MODULES : ${pkgs.glib-networking}/lib/gio/modules
              --set-default SSL_CERT_FILE ${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt
              --prefix GST_PLUGIN_SYSTEM_PATH_1_0 : ${pkgs.lib.makeSearchPath "lib/gstreamer-1.0" (with pkgs.gst_all_1; [ gst-plugins-base gst-plugins-good gst-plugins-bad gst-libav ])}
            )
          '';

          meta = with pkgs.lib; {
            description = "One GTK4 window for all of Balraj's Muses (per-Muse WebKitGTK sessions, badges)";
            homepage = "https://github.com/BalrajSinghGidda/corner-table";
            license = licenses.mit;
            mainProgram = "corner-table";
            platforms = platforms.linux;
          };
        };

        devShells.default = pkgs.mkShell {
          packages = [
            pythonEnv
            pkgs.gtk4
            pkgs.libadwaita
            pkgs.webkitgtk_6_0
            pkgs.gobject-introspection
            pkgs.glib-networking
            pkgs.cacert
            # WebKitGTK media: muse.ai hangs mid-load (frozen page,
            # dead clicks, system lag) when GStreamer elements like
            # appsink/autoaudiosink are missing (NixOS 2027-01-02);
            # Arch had them system-wide.
            pkgs.gst_all_1.gstreamer
            pkgs.gst_all_1.gst-plugins-base
            pkgs.gst_all_1.gst-plugins-good
            pkgs.gst_all_1.gst-plugins-bad
            pkgs.gst_all_1.gst-libav
          ];
        };
      });
}

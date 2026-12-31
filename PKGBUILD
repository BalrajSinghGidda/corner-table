# Maintainer: Balraj Singh Gidda
pkgname=corner-table
pkgver=0.1.0
pkgrel=1
pkgdesc="One GTK4 window for all of Balraj's Muses (per-Muse WebKitGTK sessions, badges)"
arch=('any')
license=('MIT')
depends=('python' 'python-gobject' 'gtk4' 'libadwaita' 'webkitgtk-6.0')
source=('corner_table.py'
        'corner-table-toggle'
        'LICENSE')
sha256sums=('SKIP'
            'SKIP'
            'SKIP')

package() {
    install -Dm755 "$srcdir/corner_table.py" "$pkgdir/usr/bin/corner-table"
    install -Dm755 "$srcdir/corner-table-toggle" "$pkgdir/usr/bin/corner-table-toggle"
    install -Dm644 "$startdir/data/ai.muse.CornerTable.desktop" \
        "$pkgdir/usr/share/applications/ai.muse.CornerTable.desktop"
    local s
    for s in 32 48 64 96 144 192 256 512; do
        install -Dm644 "$startdir/data/icons/${s}.png" \
            "$pkgdir/usr/share/icons/hicolor/${s}x${s}/apps/ai.muse.CornerTable.png"
    done
    install -Dm644 "$srcdir/LICENSE" "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}

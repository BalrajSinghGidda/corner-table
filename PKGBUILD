# Maintainer: Balraj Singh Gidda
pkgname=hogwarts
pkgver=0.1.0
pkgrel=1
pkgdesc="One GTK4 window for all of Balraj's Muses (per-Muse WebKitGTK sessions, badges)"
arch=('any')
license=('MIT')
depends=('python' 'python-gobject' 'gtk4' 'libadwaita' 'webkitgtk-6.0')
source=('hogwarts.py'
        'hogwarts-toggle'
        'LICENSE')
sha256sums=('SKIP'
            'SKIP'
            'SKIP')

package() {
    install -Dm755 "$srcdir/hogwarts.py" "$pkgdir/usr/bin/hogwarts"
    install -Dm755 "$srcdir/hogwarts-toggle" "$pkgdir/usr/bin/hogwarts-toggle"
    install -Dm644 "$startdir/data/ai.muse.Hogwarts.desktop" \
        "$pkgdir/usr/share/applications/ai.muse.Hogwarts.desktop"
    local s
    for s in 32 48 64 96 144 192 256 512; do
        install -Dm644 "$startdir/data/icons/${s}.png" \
            "$pkgdir/usr/share/icons/hicolor/${s}x${s}/apps/ai.muse.Hogwarts.png"
    done
    install -Dm644 "$srcdir/LICENSE" "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}

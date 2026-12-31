image := "ghcr.io/mrwaip/vpn-deck-builder"
tag := "latest"

# Show available recipes
default:
    @just --list

# Install JS dependencies
install:
    pnpm install

# Unit tests (no root, no binaries)
test:
    python3 -m unittest discover -s tests -t .

# Unit tests inside a Steam Deck OS container (holo-base, its Python)
test-holo:
    bash infra/test-smoke.sh

# End-to-end: real awg-quick / amneziawg-go / sing-box in a privileged container
test-e2e: build-image-local
    bash infra/test-e2e.sh

# Type checks: Python (pyright strict) and TypeScript
typecheck:
    pyright
    pnpm exec tsc --noEmit

# Browser E2E tests (Playwright: LAN/QR import UI + landing pages)
test-pw:
    pnpm test:pw

# Everything CI runs
check: typecheck test test-pw test-e2e

# Build the builder image locally (used by e2e and build-binaries)
build-image-local:
    docker build --platform linux/amd64 -t vpn-deck-builder:local -f infra/Dockerfile .

# Build the builder Docker image
build-image:
    docker build -t {{ image }}:{{ tag }} -f infra/Dockerfile .

# Push the builder image to GHCR
push-image: build-image
    docker push {{ image }}:{{ tag }}

# Extract AmneziaWG and sing-box binaries from Docker image to ./bin/
build-binaries:
    bash infra/extract-binaries.sh

# Build plugin zip (copies binaries to bin/, packs via Decky CLI)
build-plugin:
    bash infra/build-plugin.sh

# Deploy built plugin directly to Steam Deck / Steam Machine over SSH
deploy host="deck@steamdeck.local" key="$HOME/.ssh/id_ed25519":
    pnpm build
    ssh -i {{ key }} {{ host }} 'mkdir -p /tmp/vpn-deck-stage'
    rsync -az --delete -e "ssh -i {{ key }}" main.py package.json plugin.json defaults/defaults.txt dist py_modules bin {{ host }}:/tmp/vpn-deck-stage/
    ssh -i {{ key }} {{ host }} 'sudo rsync -a --delete /tmp/vpn-deck-stage/ /home/deck/homebrew/plugins/vpn-deck/ && sudo chmod +x /home/deck/homebrew/plugins/vpn-deck/bin/* && sudo systemctl restart plugin_loader'

# Release (bump version, build, publish GitHub release)
release bump="patch":
    pnpm release:{{ bump }}

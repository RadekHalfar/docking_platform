#!/usr/bin/env bash
# Build all Docker images for MCP Docking System
# Linux/macOS version of docker_build.ps1
#
# No `set -e`: every build's result is counted, and the summary is printed on every path that
# built something, before the exit (0 when every build succeeded, 1 otherwise).

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

echo "================================================================================"
echo -e "${CYAN}MCP Docking System - Docker Image Builder${NC}"
echo "================================================================================"
echo ""

# Parse arguments
#   --tag <tag>      image tag (default: latest); services build FROM the base with the same
#                    tag, so another tag never replaces the images a running stack uses
#   --service <s>    build one service (repeatable)
#   --no-cache
#   --test           after each image, its test image mcp-<image>-test:<tag>: the image plus
#                    the test runner (docker/test.Dockerfile, requirements/test.txt)
NO_CACHE=""
TAG="latest"
TEST=""
SERVICES=()

while [[ $# -gt 0 ]]; do
    case $1 in
        --no-cache)
            NO_CACHE="--no-cache"
            shift
            ;;
        --service)
            if [[ $# -lt 2 ]]; then echo -e "${RED}--service needs a value${NC}"; exit 1; fi
            SERVICES+=("$2")
            shift 2
            ;;
        --tag)
            if [[ $# -lt 2 ]]; then echo -e "${RED}--tag needs a value${NC}"; exit 1; fi
            TAG="$2"
            shift 2
            ;;
        --test)
            TEST=1
            shift
            ;;
        *)
            echo -e "${RED}Unknown option: $1${NC}"
            exit 1
            ;;
    esac
done

# Every build runs in this script's folder (the repository root), wherever it is started from.
cd "$(dirname "$0")" || exit 1

ALL_SERVICES=("base" "rcsb-downloader" "ligand-preparer" "protein-preparer" "moldina-runner" "ui")

# Default to building all services
if [ ${#SERVICES[@]} -eq 0 ]; then
    SERVICES=("${ALL_SERVICES[@]}")
fi

# An unknown name is refused before anything is built.
for service in "${SERVICES[@]}"; do
    case " ${ALL_SERVICES[*]} " in
        *" $service "*) ;;
        *)
            echo -e "${RED}Unknown service: $service${NC}"
            echo -e "${YELLOW}Available services: ${ALL_SERVICES[*]}${NC}"
            exit 1
            ;;
    esac
done

# Every service builds FROM mcp-docking-base:<tag>, so the base is built first, once, whenever a
# service is built (named or not); the rest keep their order, each once.
ordered=()
for service in "${SERVICES[@]}"; do
    if [ "$service" != "base" ]; then
        ordered=("base")
    fi
done
for service in "${SERVICES[@]}"; do
    case " ${ordered[*]} " in
        *" $service "*) ;;
        *) ordered+=("$service") ;;
    esac
done
SERVICES=("${ordered[@]}")

echo -e "${GREEN}Building services: ${SERVICES[*]}${NC}"
echo ""

# Build function: build_image <service> <dockerfile> <image ref> <description> [docker build args]
build_image() {
    local service=$1
    local dockerfile=$2
    local tag=$3
    local description=$4
    shift 4
    
    echo "────────────────────────────────────────────────────────────────────────────"
    echo -e "${CYAN}📦 Building: $service${NC}"
    echo -e "   Description: $description"
    echo -e "   Dockerfile: $dockerfile"
    echo -e "   Tag: $tag"
    echo ""
    
    start_time=$(date +%s)
    
    if docker build -f "$dockerfile" -t "$tag" --build-arg "BASE_TAG=$TAG" "$@" $NO_CACHE .; then
        end_time=$(date +%s)
        duration=$((end_time - start_time))
        echo -e "${GREEN}✅ Successfully built $service in ${duration}s${NC}"
        echo ""
        return 0
    else
        echo -e "${RED}❌ Failed to build $service${NC}"
        echo ""
        return 1
    fi
}

# Build images
success_count=0
fail_count=0
total_start_time=$(date +%s)

for service in "${SERVICES[@]}"; do
    # A test image runs as its runtime image does: the base as root (script-runner and
    # tools/mutate.sh install into it), the services as appuser.
    run_as=appuser
    case $service in
        base)
            dockerfile="docker/base.Dockerfile"; image="mcp-docking-base"; run_as=root
            description="Base image with Python and the shared core" ;;
        rcsb-downloader)
            dockerfile="docker/rcsb_downloader.Dockerfile"; image="mcp-rcsb-downloader"
            description="RCSB PDB structure downloader" ;;
        ligand-preparer)
            dockerfile="docker/ligand_preparer.Dockerfile"; image="mcp-ligand-preparer"
            description="Ligand preparation service" ;;
        protein-preparer)
            dockerfile="docker/protein_preparer.Dockerfile"; image="mcp-protein-preparer"
            description="Protein preparation service" ;;
        moldina-runner)
            dockerfile="docker/moldina_runner.Dockerfile"; image="mcp-moldina-runner"
            description="Moldina molecular docking service" ;;
        ui)
            dockerfile="Dockerfile.ui"; image="mcp-docking-ui"
            description="NiceGUI web UI" ;;
        *)
            echo -e "${RED}Unknown service: $service${NC}"
            fail_count=$((fail_count + 1))
            continue
            ;;
    esac

    if build_image "$service" "$dockerfile" "$image:$TAG" "$description"; then
        success_count=$((success_count + 1))
    else
        fail_count=$((fail_count + 1))
        echo -e "${YELLOW}⚠️  Stopping build due to failure${NC}"
        break
    fi
    if [ -n "$TEST" ]; then
        if build_image "$service-test" "docker/test.Dockerfile" "$image-test:$TAG" \
                "$description, with the test runner" \
                --build-arg "IMAGE=$image:$TAG" --build-arg "RUN_AS=$run_as"; then
            success_count=$((success_count + 1))
        else
            fail_count=$((fail_count + 1))
            echo -e "${YELLOW}⚠️  Stopping build due to failure${NC}"
            break
        fi
    fi
done

total_end_time=$(date +%s)
total_duration=$((total_end_time - total_start_time))

echo "================================================================================"
echo -e "${CYAN}BUILD SUMMARY${NC}"
echo "================================================================================"
echo ""
echo -e "${GREEN}✅ Successful: $success_count${NC}"
echo -e "${RED}❌ Failed: $fail_count${NC}"
echo -e "${CYAN}⏱️  Total time: ${total_duration}s${NC}"
echo ""

if [ $fail_count -eq 0 ]; then
    echo -e "${GREEN}🎉 All images built successfully!${NC}"
    echo ""
    echo -e "${CYAN}Next steps:${NC}"
    echo "  1. View images: docker images | grep mcp"
    echo "  2. Start services: docker compose up -d"
    echo "  3. Check status: docker compose ps"
    echo "  4. View logs: docker compose logs -f"
    exit 0
else
    echo -e "${RED}❌ Build failed. Check errors above.${NC}"
    exit 1
fi

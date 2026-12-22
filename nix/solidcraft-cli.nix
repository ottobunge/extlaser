# SolidCraft's command line tool, taken from the official AppImage (x86_64 Linux only).
#
# Only the headless CLI is needed to build the parts; the desktop application
# is not wrapped.  The source and its checksum are the public release of
# tangency-labs/solidcraft: the hash is the one in the release's SHA256SUMS.txt.
{
  lib,
  appimageTools,
  fetchurl,
  makeWrapper,
  runCommand,
  vulkan-loader,
}:

let
  pname = "solidcraft";
  version = "0.58.0";
  src = fetchurl {
    url = "https://github.com/tangency-labs/solidcraft/releases/download/v${version}/solidcraft-${version}-linux-x86_64.AppImage";
    hash = "sha256-YJBm7qAtRJB8ODy1GZ4kbvmg2TtpX6VkDDUd9leuCEo=";
  };
  extracted = appimageTools.extract { inherit pname version src; };
in

runCommand "solidcraft-cli-${version}"
  {
    nativeBuildInputs = [ makeWrapper ];
    meta = {
      description = "Headless command line tool of SolidCraft";
      homepage = "https://github.com/tangency-labs/solidcraft";
      license = with lib.licenses; [
        mit
        asl20
      ];
      mainProgram = "solidcraft-cli";
      platforms = [ "x86_64-linux" ];
    };
  }
  ''
    mkdir -p "$out/bin"
    # The OpenGL backend can return an empty snapshot for a translucent body.
    makeWrapper "${extracted}/usr/bin/solidcraft-cli" "$out/bin/solidcraft-cli" \
      --suffix LD_LIBRARY_PATH : "${lib.makeLibraryPath [ vulkan-loader ]}"
  ''

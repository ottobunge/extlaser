{
  description = "extlaser: a parametric CO2 laser cutter as a SolidCraft assembly";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      lib = nixpkgs.lib;
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = lib.genAttrs systems;
      pkgsFor = system: nixpkgs.legacyPackages.${system};
      pythonFor = pkgs: pkgs.python3.withPackages (ps: with ps; [ pytest ]);
      # The CLI's AppImage is x86_64 only; elsewhere the shell still works when
      # SOLIDCRAFT_CLI points at an installation.
      cliFor = pkgs: if pkgs.stdenv.hostPlatform.isx86_64 then pkgs.callPackage ./nix/solidcraft-cli.nix { } else null;
    in
    {
      packages = forAllSystems (system: {
        solidcraft-cli = cliFor (pkgsFor system);
        default = cliFor (pkgsFor system);
      });

      checks = forAllSystems (system:
        let pkgs = pkgsFor system;
        in {
          layout-matrix = pkgs.runCommand "extlaser-layout-matrix" {
            nativeBuildInputs = [ pkgs.python3 ];
          } ''
            cd ${self}
            export PYTHONDONTWRITEBYTECODE=1
            python -m extlaser matrix > "$out"
          '';
          flexible-clearance-matrix = pkgs.runCommand "extlaser-flexible-clearance-matrix" {
            nativeBuildInputs = [ (pythonFor pkgs) ];
          } ''
            cd ${self}
            export PYTHONDONTWRITEBYTECODE=1
            python -m pytest tests/test_flexible_matrix.py -q -p no:cacheprovider > "$out"
          '';
        });

      devShells = forAllSystems (
        system:
        let
          pkgs = pkgsFor system;
          cli = cliFor pkgs;
        in
        {
          default = pkgs.mkShell {
            name = "extlaser";
          packages = [ (pythonFor pkgs) pkgs.go-task pkgs.ruff ] ++ lib.optional (cli != null) cli;
            SOLIDCRAFT_NO_DESKTOP_INTEGRATION = "1";
          };
        }
      );
    };
}

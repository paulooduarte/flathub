# Como publicar o SyncDrive no Flathub

Este branch contém:

| Caminho | O que é |
| --- | --- |
| `syncdrive/` | Código-fonte do app (Python + GTK 4/libadwaita, usa o rclone) |
| `io.github.paulooduarte.SyncDrive.yml` | Manifesto Flatpak (inclui o rclone para x86_64 e aarch64) |

O ID antigo `com.syncdrive.Flatpak` foi trocado por `io.github.paulooduarte.SyncDrive`,
porque o Flathub exige que o ID seja de um domínio que você controla. Para projetos no
GitHub isso é `io.github.<usuário>.<Projeto>`.

O ícone também foi refeito. O anterior usava os logos do Google Drive e do OneDrive,
que são marcas registradas, e o Flathub rejeita apps com isso.

## Passo a passo

1. **Criar o repositório do app.** Crie `github.com/paulooduarte/SyncDrive` (público)
   e copie para ele o conteúdo da pasta `syncdrive/` (na raiz do repositório novo).
   O manifesto também pode ficar lá, trocando `path: syncdrive` por `path: .`.

2. **Testar o Flatpak no seu Linux:**

   ```sh
   flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
   flatpak install --user flathub org.gnome.Sdk//50 org.gnome.Platform//50 org.flatpak.Builder
   flatpak run org.flatpak.Builder --user --install --force-clean build-dir io.github.paulooduarte.SyncDrive.yml
   flatpak run io.github.paulooduarte.SyncDrive
   ```

   Conecte as duas contas e rode uma tarefa com **Simular** antes de sincronizar de verdade.

3. **Criar a versão 1.0.0.** No repositório do app: `git tag v1.0.0 && git push --tags`.
   A imagem da tela precisa estar acessível em
   `https://raw.githubusercontent.com/paulooduarte/SyncDrive/v1.0.0/data/screenshots/main.png`.

4. **Apontar o manifesto para a tag.** No `io.github.paulooduarte.SyncDrive.yml`, troque
   o source `type: dir` pelo bloco `type: git` que está comentado, com o hash do commit da tag.

5. **Rodar o linter do Flathub:**

   ```sh
   flatpak run --command=flatpak-builder-lint org.flatpak.Builder manifest io.github.paulooduarte.SyncDrive.yml
   flatpak run --command=flatpak-builder-lint org.flatpak.Builder repo repo
   ```

6. **Abrir a PR de submissão:** faça fork de `flathub/flathub`, crie um branch a partir de
   **`new-pr`** (não do `master`), adicione **só o manifesto** e abra a PR com base
   `new-pr`. O template pede uma gravação de tela do app funcionando.

## Situação atual

- Testado aqui: testes unitários, validação do `.desktop` e do metainfo, e o app rodando
  de verdade com o rclone (simular, copiar, bisync inicial e incremental, parar).
  Nesses testes, pastas locais fizeram o papel das nuvens.
- Não testado aqui: login real no Google/Microsoft, porque este ambiente não tem acesso a
  esses serviços, e o build Flatpak completo, porque o Flathub está bloqueado aqui.
  Faça o passo 2 antes de enviar.
- O linter do Flathub só acusou a falta do repositório `paulooduarte/SyncDrive`
  (passo 1). Isso é esperado.

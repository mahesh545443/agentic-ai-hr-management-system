# Put the app on a public link with Azure Container Apps

**Status:** the Docker image has been built and run locally. These Azure steps have not been run yet.

Three words first:

- An **image** is a packed copy of the app with everything it needs.
- A **container** is that image running.
- **Azure Container Apps** runs the container and gives it a public `https://` address.

## What it costs

Azure gives each subscription 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests free every month ([pricing](https://azure.microsoft.com/en-us/pricing/details/container-apps/)). This app uses 1 vCPU and 2 GiB, so that is 50 hours of running time a month. It stops by itself when nobody has it open, and a stopped app costs nothing. An open browser tab keeps it running, so close the tab when you finish. OpenAI use is billed separately by OpenAI.

## 1. Publish the image

1. Push this project to a public GitHub repository, on the `main` branch.
2. Open the **Actions** tab and wait for **Test and publish** to turn green.
3. On your GitHub profile, open **Packages**, then this package, then **Package settings**, and change its visibility to **Public**.

## 2. Create the app

Open <https://shell.azure.com> and choose **Bash**. Nothing needs to be installed. Change the image name on the first line to your GitHub name and repository, in small letters.

```bash
IMAGE=ghcr.io/your-github-name/your-repository:latest
REGION=centralindia

read -rsp "Paste your OpenAI key, then press Enter: " OPENAI_KEY; echo

az extension add --name containerapp --upgrade
az provider register --namespace Microsoft.App --wait

az group create --name hr-demo --location $REGION
az containerapp env create --name hr-env --resource-group hr-demo --location $REGION --logs-destination none

az containerapp create --name hr-assistant --resource-group hr-demo --environment hr-env \
  --image $IMAGE --ingress external --target-port 8501 \
  --cpu 1 --memory 2Gi --min-replicas 0 --max-replicas 1 \
  --secrets openai-key="$OPENAI_KEY" \
  --env-vars OPENAI_API_KEY=secretref:openai-key \
  --query properties.configuration.ingress.fqdn --output tsv
```

The last line printed is your address. Open it with `https://` in front. The first page after a quiet period is slow, because the container has to start.

The key is stored as an Azure secret. It is not in the image or in GitHub.

## 3. Update it later

After GitHub has published a new image:

```bash
az containerapp update --name hr-assistant --resource-group hr-demo --image $IMAGE \
  --revision-suffix "v$(date +%s)"
```

## If something goes wrong

| You see | Do this |
| --- | --- |
| The region is not allowed | Student accounts allow only some regions. Try `southeastasia` or `eastus` |
| The image cannot be pulled | Make the GitHub package public, and check that the name is in small letters |
| The page does not open | Run `az containerapp logs show --name hr-assistant --resource-group hr-demo --follow` |
| Answers say "basic mode" | The key is missing or was not accepted. Delete the app and create it again with the right key |

## Remove everything

```bash
az group delete --name hr-demo
```

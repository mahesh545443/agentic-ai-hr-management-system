# Put the app on a public link with Azure Container Apps

**Status:** running on Azure in Central India since 27 December 2026: <https://hr-assistant.kindmushroom-bfc2fe30.centralindia.azurecontainerapps.io>

A few words you'll see below:

- An **image** is a packed copy of the app with everything it needs.
- A **container** is that image running.
- **Azure Container Apps** runs the container and gives it a public `https://` address.

## What it costs

Azure gives each subscription 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests free every month ([pricing](https://azure.microsoft.com/en-us/pricing/details/container-apps/)). This app uses 1 vCPU and 2 GiB, so that is 50 hours of running time a month. When nobody has it open, it stops by itself and costs nothing. A browser tab left open keeps it running, so close the tab when you're done. OpenAI bills you separately for what the AI uses.

## Go live

You don't need to build anything. Each time a change on `main` passes the tests, GitHub publishes a new public image.

1. Open <https://shell.azure.com>, sign in and choose **Bash**. If it asks about storage, choose **No storage account required** and your subscription.
2. Paste this line and press Enter:

   ```bash
   bash <(curl -fsSL https://raw.githubusercontent.com/mahesh545443/agentic-ai-hr-management-system/main/deploy/azure.sh)
   ```

3. Paste your OpenAI key when it asks. You won't see it on the screen while you paste it. It is saved as an Azure secret and never goes into the image or GitHub.

After a few minutes it prints your `https://` address. If nobody has used the app for a while, the first page is slow because the container has to start.

[deploy/azure.sh](../deploy/azure.sh) is a short script with comments. It creates one resource group, one Container Apps environment without paid logs, and one app with 1 vCPU, 2 GiB, and between zero and one running copies.

## Update it later

Run the same line again. It finds the app you already have and starts the newest version.

## If something goes wrong

| You see | Do this |
| --- | --- |
| "Internal server error" from Azure | Run the same line again. It removes the failed app, tries three times, then moves to another region |
| Every region is refused | Some accounts allow only certain regions. Put an allowed one in front: `REGIONS="uaenorth" bash <(curl ...)` |
| The image cannot be pulled | Make the GitHub package public, and check that the name is in small letters |
| The page does not open | Run `az containerapp logs show --name hr-assistant --resource-group hr-demo --follow` |
| Answers say "basic mode" | The key is missing or was not accepted. Run the same line again with the right key |

## Remove everything

```bash
az group delete --name hr-demo
```

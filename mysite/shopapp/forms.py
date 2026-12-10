from django import forms

from shopapp.models import Product


class MultipleImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class ProductImagesField(forms.ImageField):
    widget = MultipleImageInput

    def clean(self, data, initial=None):
        clean_image = super().clean
        return [clean_image(image) for image in data or []]


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = "name", "price", "description", "discount", "preview"

    images = ProductImagesField(required=False)


class CSVImportForm(forms.Form):
    csv_file = forms.FileField()
